"""Thread-based OpenAI API key balancer with retry support."""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from queue import Empty, Queue
from types import SimpleNamespace
from typing import Any, Callable, Dict, List, Optional

try:
    from openai import OpenAI
except ImportError:  # pragma: no cover
    class OpenAI:  # type: ignore[misc]
        """Minimal shim used when the OpenAI client is unavailable."""

        def __init__(self, api_key: str) -> None:
            self.api_key = api_key
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(create=lambda **_kwargs: None)
            )
            self.completions = SimpleNamespace(create=lambda **_kwargs: None)
            self.embeddings = SimpleNamespace(create=lambda **_kwargs: None)
            self.images = SimpleNamespace(generate=lambda **_kwargs: None)
            self.audio = SimpleNamespace(
                transcriptions=SimpleNamespace(create=lambda **_kwargs: None),
                translations=SimpleNamespace(create=lambda **_kwargs: None),
            )


logging.basicConfig(level=logging.INFO)
LOGGER = logging.getLogger(__name__)


class RequestStatus(Enum):
    """Enumerates supported processing states for an API request."""

    PENDING = "pending"
    PROCESSING = "processing"
    SUCCESS = "success"
    FAILED = "failed"
    RETRYING = "retrying"


@dataclass
class APIRequest:
    """Represents a single OpenAI API invocation handled by the balancer.

    Attributes:
        id: Unique identifier generated for the request.
        method: Fully qualified OpenAI API method path.
        params: Parameters forwarded to the OpenAI client.
        callback: Optional handler invoked with the result and error.
        retry_count: Number of times the request has been retried.
        max_retries: Maximum number of retry attempts allowed.
        result: Successful response payload, if any.
        error: Captured exception when the request fails.
        status: Current processing status of the request.
    """

    id: str
    method: str
    params: Dict[str, Any]
    callback: Optional["RequestCallback"] = None
    retry_count: int = 0
    max_retries: int = 3
    result: Any = None
    error: Any = None
    status: RequestStatus = RequestStatus.PENDING


RequestCallback = Callable[[Any, Optional[BaseException]], None]
RequestQueue = Queue[Optional[APIRequest]]
ResultQueue = Queue[APIRequest]
RetryQueue = Queue[Optional[APIRequest]]


class WorkerThread(threading.Thread):
    """Worker that processes requests for a specific API key."""

    def __init__(
        self,
        api_key: str,
        thread_id: int,
        request_queue: RequestQueue,
        result_queue: ResultQueue,
        retry_queue: RetryQueue,
    ) -> None:
        super().__init__(daemon=True)
        self.api_key = api_key
        self.thread_id = thread_id
        self.request_queue = request_queue
        self.result_queue = result_queue
        self.retry_queue = retry_queue
        self.client = OpenAI(api_key=api_key)
        self.running = True
        self.processed_count = 0
        self.failed_count = 0
        self._setup_thread_logger()

    def _setup_thread_logger(self) -> None:
        """Initializes an isolated logger for the worker thread."""

        log_dir = Path(os.getenv("BALANCER_LOG_DIR", "balancer_logs"))
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / f"balancer_worker_{self.thread_id}.log"

        self.logger = logging.getLogger(
            f"OpenAIAPIBalancer.Worker-{self.thread_id}"
        )
        self.logger.setLevel(logging.DEBUG)
        self.logger.propagate = False

        for handler in list(self.logger.handlers):
            try:
                handler.close()
            except Exception:  # pragma: no cover - defensive cleanup
                pass
            self.logger.removeHandler(handler)

        self._file_handler = logging.FileHandler(
            str(log_path), mode="a", encoding="utf-8"
        )
        formatter = logging.Formatter(
            "%(asctime)s - %(levelname)s - %(message)s"
        )
        self._file_handler.setFormatter(formatter)
        self.logger.addHandler(self._file_handler)

    def run(self) -> None:
        """Executes the worker loop until the thread is stopped."""

        self.logger.info("Worker thread %d started", self.thread_id)
        request_count = 0

        while self.running:
            try:
                request = self.request_queue.get(timeout=1)
            except Empty:
                continue
            except Exception as exc:  # pragma: no cover - unexpected failure
                self.logger.error(
                    "Thread %d failed to retrieve work from queue: %s",
                    self.thread_id,
                    exc,
                )
                continue

            if request is None:
                break

            self._process_request(request)
            self.request_queue.task_done()
            request_count += 1

            if request_count % 10 == 0:
                self.logger.debug(
                    "Thread %d processed %d requests; sleeping for 1 second",
                    self.thread_id,
                    request_count,
                )
                time.sleep(1)

        self.logger.info(
            "Worker thread %d stopped. Processed: %d, Failed: %d",
            self.thread_id,
            self.processed_count,
            self.failed_count,
        )

    def _process_request(self, request: APIRequest) -> None:
        """Executes a single API request and handles retries."""

        request.status = RequestStatus.PROCESSING
        self.logger.debug(
            "Thread %d processing request %s", self.thread_id, request.id
        )

        try:
            result = self._call_openai_api(request.method, request.params)
        except Exception as exc:  # noqa: BLE001 - needed for retry handling
            self.logger.warning(
                "Thread %d failed to process request %s: %s",
                self.thread_id,
                request.id,
                exc,
            )
            request.error = exc
            request.status = RequestStatus.FAILED
            request.retry_count += 1
            self.failed_count += 1

            if request.retry_count < request.max_retries:
                request.status = RequestStatus.RETRYING
                self.retry_queue.put(request)
            else:
                self.result_queue.put(request)
                if request.callback:
                    request.callback(None, error=exc)
            return

        request.result = result
        request.status = RequestStatus.SUCCESS
        self.processed_count += 1
        self.result_queue.put(request)

        if request.callback:
            request.callback(result, error=None)

    def _call_openai_api(self, method: str, params: Dict[str, Any]) -> Any:
        """Dispatches the request to the appropriate OpenAI client method."""

        handler_map = {
            "chat.completions.create": self.client.chat.completions.create,
            "completions.create": self.client.completions.create,
            "embeddings.create": self.client.embeddings.create,
            "images.generate": self.client.images.generate,
            "audio.transcriptions.create": (
                self.client.audio.transcriptions.create
            ),
            "audio.translations.create": (
                self.client.audio.translations.create
            ),
        }

        try:
            handler = handler_map[method]
        except KeyError as exc:
            raise ValueError(f"Unsupported API method: {method}") from exc

        return handler(**params)

    def stop(self) -> None:
        """Signals the thread to stop and releases file handles."""

        self.running = False
        try:
            if hasattr(self, "_file_handler"):
                self.logger.removeHandler(self._file_handler)
                self._file_handler.close()
        except Exception:  # pragma: no cover - defensive cleanup
            pass


class OpenAIAPIBalancer:
    """Distributes OpenAI requests across a pool of API keys."""

    def __init__(
        self,
        api_keys: List[str],
        max_queue_size: int = 1000,
        threads_per_key: Optional[Any] = None,
        enable_dashboard: bool = False,
        dashboard_refresh_rate: float = 1.0,
        enable_web_dashboard: bool = False,
        web_dashboard_host: str = "127.0.0.1",
        web_dashboard_port: int = 8000,
    ) -> None:
        """Initializes the balancer with the provided configuration.

        Args:
            api_keys: Non-empty list of OpenAI API keys used for requests.
            max_queue_size: Maximum number of pending requests in the queue.
            threads_per_key: Thread configuration per API key. Accepts an int,
                a list aligned with ``api_keys``, or a mapping keyed by API key.
            enable_dashboard: Whether to start the real-time CLI dashboard.
            dashboard_refresh_rate: Dashboard update frequency in seconds.
            enable_web_dashboard: Whether to start the web-based dashboard.
            web_dashboard_host: Host address for the web dashboard server.
            web_dashboard_port: Port number for the web dashboard server.

        Raises:
            ValueError: If ``api_keys`` is empty or if the configuration is
                invalid.
        """

        if not api_keys:
            raise ValueError("At least one API key is required.")

        self.api_keys = api_keys
        self._threads_per_key = self._resolve_threads_per_key(threads_per_key)
        self.num_workers = sum(self._threads_per_key)

        self.request_queue: RequestQueue = Queue(maxsize=max_queue_size)
        self.result_queue: ResultQueue = Queue()
        self.retry_queue: RetryQueue = Queue()

        self.total_requests = 0
        self.request_counter_lock = threading.Lock()
        self.running = True

        self.workers: List[WorkerThread] = []
        self._create_workers()

        self.retry_dispatcher = threading.Thread(
            target=self._retry_dispatcher_loop, daemon=True
        )
        self.retry_dispatcher.start()

        # Initialize CLI dashboard if requested
        self.dashboard: Optional[Any] = None
        if enable_dashboard:
            try:
                from .dashboard import BalancerDashboard

                self.dashboard = BalancerDashboard(
                    self, refresh_rate=dashboard_refresh_rate
                )
                self.dashboard.start()
                LOGGER.info("CLI Dashboard started")
            except ImportError:
                LOGGER.warning(
                    "Dashboard requested but 'rich' library not installed. "
                    "Install with: uv add rich"
                )

        # Initialize web dashboard if requested
        self.web_dashboard: Optional[Any] = None
        if enable_web_dashboard:
            try:
                from .web_dashboard import WebDashboard

                self.web_dashboard = WebDashboard(
                    self,
                    host=web_dashboard_host,
                    port=web_dashboard_port,
                    refresh_rate=dashboard_refresh_rate,
                )
                self.web_dashboard.start()
                LOGGER.info(
                    "Web Dashboard started at http://%s:%d",
                    web_dashboard_host,
                    web_dashboard_port,
                )
            except ImportError:
                LOGGER.warning(
                    "Web dashboard requested but required libraries not installed. "
                    "Install with: uv add fastapi uvicorn[standard] websockets"
                )

        LOGGER.info(
            "OpenAIAPIBalancer initialized with %d workers across %d API keys",
            self.num_workers,
            len(self.api_keys),
        )
    
    def _resolve_threads_per_key(
        self, threads_per_key: Optional[Any]
    ) -> List[int]:
        """Normalizes the per-key thread configuration into a list of counts."""

        key_count = len(self.api_keys)

        if isinstance(threads_per_key, int):
            return [max(1, int(threads_per_key))] * key_count

        if isinstance(threads_per_key, list):
            if len(threads_per_key) == 1:
                return [max(1, int(threads_per_key[0]))] * key_count
            if len(threads_per_key) != key_count:
                raise ValueError(
                    "threads_per_key list length must match number of api_keys"
                )
            return [max(1, int(value)) for value in threads_per_key]

        if isinstance(threads_per_key, dict):
            return [
                max(1, int(threads_per_key.get(key, 1)))
                for key in self.api_keys
            ]

        env_value = os.getenv("BALANCER_THREADS_PER_KEY", "1")

        try:
            if "," not in env_value:
                return [max(1, int(env_value))] * key_count

            parts = [
                segment.strip() for segment in env_value.split(",") if segment
            ]
            if len(parts) == 1:
                return [max(1, int(parts[0]))] * key_count
            if len(parts) != key_count:
                LOGGER.warning(
                    "Threads-per-key count %s != %s; defaulting to 1 per key.",
                    len(parts),
                    key_count,
                )
                return [1] * key_count
            return [max(1, int(part)) for part in parts]
        except ValueError:
            LOGGER.warning(
                "Invalid threads-per-key '%s'; defaulting to 1 per key.",
                env_value,
            )
            return [1] * key_count
    
    def _create_workers(self) -> None:
        """Spawns worker threads according to the configured allocation."""

        thread_id_counter = 0
        for key_index, api_key in enumerate(self.api_keys):
            num_threads = self._threads_per_key[key_index]
            for _ in range(num_threads):
                worker = WorkerThread(
                    api_key=api_key,
                    thread_id=thread_id_counter,
                    request_queue=self.request_queue,
                    result_queue=self.result_queue,
                    retry_queue=self.retry_queue,
                )
                worker.start()
                self.workers.append(worker)
                thread_id_counter += 1
    
    def _retry_dispatcher_loop(self) -> None:
        """Continuously redispatches failed requests for another attempt."""

        while self.running:
            try:
                request = self.retry_queue.get(timeout=1)
            except Empty:
                continue
            except Exception as exc:  # pragma: no cover - unexpected failure
                LOGGER.error(
                    "Retry dispatcher failed to retrieve item: %s", exc
                )
                continue

            if request is None:
                break

            LOGGER.info(
                "Retrying request %s (attempt %s/%s)",
                request.id,
                request.retry_count,
                request.max_retries,
            )
            self.request_queue.put(request)
    
    def submit_request(
        self,
        method: str,
        params: Dict[str, Any],
        callback: Optional[RequestCallback] = None,
        max_retries: int = 3,
    ) -> str:
        """Enqueues a raw OpenAI API request for processing.

        Args:
            method: Fully qualified OpenAI method name (e.g.,
                ``chat.completions.create``).
            params: Keyword arguments forwarded to the OpenAI client.
            callback: Optional handler invoked with the result and error.
            max_retries: Maximum number of retry attempts for failures.

        Returns:
            Generated identifier for the submitted request.
        """

        with self.request_counter_lock:
            self.total_requests += 1
            request_id = f"req_{self.total_requests}_{time.time()}"

        request = APIRequest(
            id=request_id,
            method=method,
            params=params,
            callback=callback,
            max_retries=max_retries,
        )

        self.request_queue.put(request)
        LOGGER.debug("Request %s submitted", request_id)
        return request_id
    
    def submit_chat_completion(
        self,
        model: str,
        messages: List[Dict[str, str]],
        callback: Optional[RequestCallback] = None,
        **kwargs: Any,
    ) -> str:
        """Submits a chat completion request.

        Args:
            model: Target model identifier.
            messages: Chat message payload forwarded to the API.
            callback: Optional handler invoked when the request completes.
            **kwargs: Additional OpenAI chat completion parameters.

        Returns:
            Generated identifier for the submitted request.
        """

        max_retries = kwargs.pop("max_retries", 3)
        params = {"messages": messages, "model": model, **kwargs}

        try:
            if isinstance(model, str) and (
                model.startswith("gpt-5") or "gpt-5" in model
            ):
                if (
                    "max_tokens" in params
                    and "max_completion_tokens" not in params
                ):
                    params["max_completion_tokens"] = params.pop("max_tokens")
        except Exception:  # pragma: no cover - defensive casting
            pass

        return self.submit_request(
            "chat.completions.create",
            params,
            callback=callback,
            max_retries=max_retries,
        )
    
    def submit_embedding(
        self, input: str, model: str = "text-embedding-ada-002", **kwargs: Any
    ) -> str:
        """Submits an embedding request.

        Args:
            input: Input text forwarded to the embeddings endpoint.
            model: Target embedding model identifier.
            **kwargs: Additional OpenAI embedding parameters.

        Returns:
            Generated identifier for the submitted request.
        """

        params = {"input": input, "model": model, **kwargs}
        return self.submit_request("embeddings.create", params)
    
    def get_result(
        self, timeout: Optional[float] = None
    ) -> Optional[APIRequest]:
        """Retrieves the next available result from the queue."""

        try:
            return self.result_queue.get(timeout=timeout)
        except Empty:
            return None
    
    def get_result_by_id(
        self, request_id: str, timeout: Optional[float] = None
    ) -> Optional[APIRequest]:
        """Blocks until the specified result is available or times out."""

        start_time = time.time()
        deadline = start_time + (timeout or 60)

        while time.time() < deadline:
            try:
                result = self.result_queue.get(timeout=0.1)
            except Empty:
                time.sleep(0.1)
                continue

            if result.id == request_id:
                return result
            self.result_queue.put(result)

        return None
    
    def wait_for_result(
        self, request_id: str, timeout: float = 60
    ) -> APIRequest:
        """Blocks until a specific request completes or times out.

        Args:
            request_id: Identifier returned from ``submit_*`` methods.
            timeout: Maximum time in seconds to wait for the result.

        Returns:
            The completed ``APIRequest`` instance.

        Raises:
            TimeoutError: If the result is not available before ``timeout``
                expires.
        """
        result = self.get_result_by_id(request_id, timeout)
        if result is None:
            raise TimeoutError(
                f"Request {request_id} timed out after {timeout} seconds"
            )
        return result
    
    def get_all_results(self) -> List[APIRequest]:
        """Returns all currently available results without blocking."""

        results = []
        while not self.result_queue.empty():
            try:
                result = self.result_queue.get_nowait()
                results.append(result)
            except Empty:
                break
        return results
    
    def get_statistics(self) -> Dict[str, Any]:
        """Collects real-time statistics for monitoring and debugging."""

        stats = {
            "total_requests": self.total_requests,
            "pending_requests": self.request_queue.qsize(),
            "retry_requests": self.retry_queue.qsize(),
            "completed_results": self.result_queue.qsize(),
            "workers": [],
        }

        for worker in self.workers:
            stats["workers"].append(
                {
                    "thread_id": worker.thread_id,
                    "processed": worker.processed_count,
                    "failed": worker.failed_count,
                    "is_alive": worker.is_alive(),
                }
            )

        return stats
    
    def shutdown(self, wait: bool = True) -> None:
        """Stops the balancer and releases worker resources.

        Args:
            wait: When True, blocks until in-flight requests are completed.
        """

        LOGGER.info("Shutting down OpenAIAPIBalancer...")
        self.running = False

        # Stop CLI dashboard if running
        if self.dashboard is not None:
            try:
                self.dashboard.stop()
                LOGGER.info("CLI Dashboard stopped")
            except Exception as exc:  # pragma: no cover - defensive cleanup
                LOGGER.warning("Error stopping CLI dashboard: %s", exc)

        # Stop web dashboard if running
        if self.web_dashboard is not None:
            try:
                self.web_dashboard.stop()
                LOGGER.info("Web Dashboard stopped")
            except Exception as exc:  # pragma: no cover - defensive cleanup
                LOGGER.warning("Error stopping web dashboard: %s", exc)

        if wait:
            self.request_queue.join()

        for _ in self.workers:
            self.request_queue.put(None)

        self.retry_queue.put(None)

        for worker in self.workers:
            worker.stop()
            worker.join(timeout=5)

        if self.retry_dispatcher.is_alive():
            self.retry_dispatcher.join(timeout=5)

        LOGGER.info("OpenAIAPIBalancer shutdown complete")


# Unit tests (executed when this module is run directly).
if __name__ == "__main__":
    import unittest
    from unittest.mock import patch, MagicMock
    import random
    
    class TestOpenAIAPIBalancer(unittest.TestCase):
        """Integration-style tests for ``OpenAIAPIBalancer``."""
        
        def setUp(self):
            """Creates shared fixtures for each test."""
            # Mock API keys for the balancer under test.
            self.api_keys = ["test-key-1", "test-key-2", "test-key-3"]

        def tearDown(self):
            """Ensures any created balancer is shut down."""
            if hasattr(self, "balancer"):
                self.balancer.shutdown(wait=False)
        
        @patch('__main__.OpenAI')
        def test_balancer_initialization(self, _mock_openai):
            """Validates basic balancer initialization."""
            # Instantiate the balancer with placeholder keys.
            self.balancer = OpenAIAPIBalancer(self.api_keys)

            # Assert worker setup matches expectations.
            self.assertEqual(len(self.balancer.workers), 3)
            self.assertEqual(self.balancer.num_workers, 3)
            self.assertTrue(self.balancer.running)

            # Ensure each worker thread is alive.
            for worker in self.balancer.workers:
                self.assertTrue(worker.is_alive())
        
        @patch('__main__.OpenAI')
        def test_submit_and_process_requests(self, mock_openai):
            """Ensures requests are processed end-to-end."""
            # Configure a deterministic mock OpenAI response.
            mock_client = MagicMock()
            mock_response = MagicMock()
            mock_response.choices = [
                MagicMock(message=MagicMock(content="Test response"))
            ]
            mock_client.chat.completions.create.return_value = mock_response
            mock_openai.return_value = mock_client

            # Create the balancer and submit several requests.
            self.balancer = OpenAIAPIBalancer(self.api_keys)

            # Submit multiple chat completion requests.
            for i in range(5):
                self.balancer.submit_chat_completion(
                    messages=[
                        {"role": "user", "content": f"Test message {i}"}
                    ],
                    model="gpt-3.5-turbo"
                )

            # Allow time for async processing in the worker threads.
            time.sleep(2)

            # Collect all results and validate state.
            results = self.balancer.get_all_results()

            # Verify successful completion and fallback behaviour.
            self.assertGreater(len(results), 0)
            for result in results:
                self.assertIn(
                    result.status,
                    [RequestStatus.SUCCESS, RequestStatus.FAILED],
                )
                if result.status == RequestStatus.SUCCESS:
                    self.assertIsNotNone(result.result)
        
        @patch('__main__.OpenAI')
        def test_retry_mechanism(self, mock_openai):
            """Verifies retry logic recovers from transient failures."""
            # Simulate two failures followed by a successful response.
            mock_client = MagicMock()
            call_count = {'count': 0}

            def side_effect_func(**_kwargs):
                call_count['count'] += 1
                if call_count['count'] <= 2:
                    # Fail the first two attempts.
                    raise Exception("API Error: Rate limit exceeded")
                else:
                    # Third attempt succeeds.
                    mock_response = MagicMock()
                    mock_response.choices = [
                        MagicMock(
                            message=MagicMock(content="Success after retry")
                        )
                    ]
                    return mock_response

            mock_client.chat.completions.create.side_effect = side_effect_func
            mock_openai.return_value = mock_client

            # Create the balancer and submit a request with retries allowed.
            self.balancer = OpenAIAPIBalancer(self.api_keys)

            # Submit a request with retry allowance.
            self.balancer.submit_chat_completion(
                messages=[{"role": "user", "content": "Test retry"}],
                model="gpt-3.5-turbo",
                max_retries=3
            )

            # Allow time for retry attempts to complete.
            time.sleep(5)

            # Fetch the result and validate retry behaviour.
            result = self.balancer.get_result(timeout=2)

            # Ensure retries occurred and succeeded.
            self.assertIsNotNone(result)
            if result:  # Only inspect state when a result is present.
                self.assertEqual(result.status, RequestStatus.SUCCESS)
                self.assertGreater(call_count['count'], 1)
        
        @patch('__main__.OpenAI')
        def test_load_distribution(self, mock_openai):
            """Checks that the workload is distributed across workers."""
            # Track how many requests each worker handles.
            thread_request_counts = {}

            def track_thread(*_args, **_kwargs):
                thread_id = threading.current_thread().name
                thread_request_counts[thread_id] = (
                    thread_request_counts.get(thread_id, 0) + 1
                )
                mock_response = MagicMock()
                mock_response.choices = [
                    MagicMock(
                        message=MagicMock(content=f"Response from {thread_id}")
                    )
                ]
                return mock_response
            
            mock_client = MagicMock()
            mock_client.chat.completions.create.side_effect = track_thread
            mock_openai.return_value = mock_client
            
            # Spin up the balancer for the test run.
            self.balancer = OpenAIAPIBalancer(self.api_keys)

            # Submit a burst of requests to fan out.
            num_requests = 30
            for i in range(num_requests):
                self.balancer.submit_chat_completion(
                    messages=[{"role": "user", "content": f"Message {i}"}],
                    model="gpt-3.5-turbo"
                )

            # Allow time for processing.
            time.sleep(3)

            # Gather statistics for validation.
            stats = self.balancer.get_statistics()

            # Ensure at least two workers processed requests.
            processed_counts = [w['processed'] for w in stats['workers']]
            self.assertGreater(len([c for c in processed_counts if c > 0]), 1)

            # Validate that no worker is overloaded beyond an acceptable delta.
            if all(c > 0 for c in processed_counts):
                max_count = max(processed_counts)
                min_count = min(processed_counts)
                self.assertLess(max_count - min_count, num_requests // 2)
        
        @patch('__main__.OpenAI')
        def test_callback_execution(self, mock_openai):
            """Validates callbacks receive results and errors."""
            # Configure the mock response payload.
            mock_client = MagicMock()
            mock_response = MagicMock()
            mock_response.choices = [
                MagicMock(
                    message=MagicMock(content="Callback test response")
                )
            ]
            mock_client.chat.completions.create.return_value = mock_response
            mock_openai.return_value = mock_client

            # Create the balancer for the test run.
            self.balancer = OpenAIAPIBalancer(self.api_keys)

            # Capture callback invocations for later inspection.
            callback_results = []
            def test_callback(result, error=None):
                callback_results.append({'result': result, 'error': error})

            # Submit a request with a callback and wait for completion.
            self.balancer.submit_chat_completion(
                messages=[{"role": "user", "content": "Test callback"}],
                model="gpt-3.5-turbo",
                callback=test_callback
            )

            # Allow asynchronous processing.
            time.sleep(3)

            # Validate callback execution and payload integrity.
            self.assertGreater(len(callback_results), 0)
            if callback_results:
                self.assertIsNotNone(callback_results[0]['result'])
                self.assertIsNone(callback_results[0]['error'])
        
        @patch('__main__.OpenAI')
        def test_statistics(self, mock_openai):
            """Ensures statistics reporting reflects processing state."""
            # Mix successful and failed responses to populate stats.
            mock_client = MagicMock()

            def random_response(**_kwargs):
                if random.random() > 0.3:  # 70% success rate.
                    mock_response = MagicMock()
                    mock_response.choices = [
                        MagicMock(message=MagicMock(content="Success"))
                    ]
                    return mock_response
                else:
                    raise Exception("Random failure")
            
            mock_client.chat.completions.create.side_effect = random_response
            mock_openai.return_value = mock_client

            # Instantiate the balancer.
            self.balancer = OpenAIAPIBalancer(self.api_keys)

            # Submit a batch of requests.
            for i in range(20):
                self.balancer.submit_chat_completion(
                    messages=[{"role": "user", "content": f"Stats test {i}"}],
                    model="gpt-3.5-turbo",
                    max_retries=1  # Reduce retries to speed up the test.
                )

            # Allow workers to complete processing.
            time.sleep(3)

            # Query statistics and validate key metrics.
            stats = self.balancer.get_statistics()

            self.assertEqual(stats['total_requests'], 20)
            self.assertIn('pending_requests', stats)
            self.assertIn('retry_requests', stats)
            self.assertIn('completed_results', stats)
            self.assertEqual(len(stats['workers']), 3)

            total_processed = sum(w['processed'] for w in stats['workers'])
            self.assertGreater(total_processed, 0)
        
        @patch('__main__.OpenAI')
        def test_api_key_fallback(self, mock_openai):
            """Validates fallback behaviour when a key consistently fails."""
            # Track which API key handled each request.
            call_history = []

            def create_mock_client(api_key):
                mock_client = MagicMock()

                def mock_api_call(**_kwargs):
                    call_history.append(api_key)

                    # Force the first key to fail consistently.
                    if api_key == "test-key-1":
                        raise Exception(f"API key {api_key} is invalid")

                    # All other keys succeed.
                    mock_response = MagicMock()
                    mock_response.choices = [
                        MagicMock(
                            message=MagicMock(content=f"Success with {api_key}")
                        )
                    ]
                    return mock_response

                mock_client.chat.completions.create.side_effect = mock_api_call
                return mock_client

            mock_openai.side_effect = create_mock_client

            # Instantiate the balancer.
            self.balancer = OpenAIAPIBalancer(self.api_keys)

            # Submit a series of requests.
            num_requests = 10
            for i in range(num_requests):
                self.balancer.submit_chat_completion(
                    messages=[{"role": "user", "content": f"Test {i}"}],
                    model="gpt-3.5-turbo",
                    max_retries=3
                )

            # Allow processing to complete.
            time.sleep(5)

            # Collect results and statistics for assertions.
            results = self.balancer.get_all_results()
            stats = self.balancer.get_statistics()

            self.assertGreater(
                len(results), 0, "Expected at least one completed result"
            )

            total_processed = sum(w['processed'] for w in stats['workers'])
            self.assertGreater(
                total_processed, 0, "Expected at least one processed request"
            )

            worker_0 = stats['workers'][0]
            if worker_0['failed'] > 0:
                LOGGER.info(
                    "Worker 0 failed %d times (expected for the test)",
                    worker_0['failed'],
                )

                successful = [
                    r for r in results if r.status == RequestStatus.SUCCESS
                ]
                LOGGER.info(
                    "Despite failures, %d requests succeeded",
                    len(successful),
                )

            worker_stats = [
                (idx, worker['processed'], worker['failed'])
                for idx, worker in enumerate(stats['workers'])
            ]
            LOGGER.info(
                "Fallback summary: req=%d, results=%d, processed=%d, "
                "worker_stats=%s",
                num_requests,
                len(results),
                total_processed,
                worker_stats,
            )
        
        @patch('__main__.OpenAI')
        def test_graceful_shutdown(self, mock_openai):
            """Confirms the balancer shuts down gracefully."""
            mock_client = MagicMock()
            mock_response = MagicMock()
            mock_response.choices = [
                MagicMock(message=MagicMock(content="Shutdown test"))
            ]

            # Add delay to emulate in-flight request handling.
            def delayed_response(**_kwargs):
                time.sleep(0.5)
                return mock_response

            mock_client.chat.completions.create.side_effect = delayed_response
            mock_openai.return_value = mock_client

            # Instantiate the balancer and queue several requests.
            self.balancer = OpenAIAPIBalancer(self.api_keys)

            # Submit a few requests.
            for i in range(5):
                self.balancer.submit_chat_completion(
                    messages=[
                        {"role": "user", "content": f"Shutdown test {i}"}
                    ],
                    model="gpt-3.5-turbo"
                )

            # Shutdown should block until requests complete.
            self.balancer.shutdown(wait=True)

            # Verify workers stop as expected.
            time.sleep(1)
            for worker in self.balancer.workers:
                self.assertFalse(worker.is_alive())

            # Ensure the retry dispatcher stops as well.
            self.assertFalse(self.balancer.retry_dispatcher.is_alive())
    
    # Execute tests when the module is invoked directly.
    unittest.main(argv=[''], exit=False, verbosity=2)
