"""Thread-based OpenAI API key balancer with retry support."""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from queue import Empty, Queue
from types import SimpleNamespace
from typing import Any, Callable, Deque, Dict, List, Optional, Set, Tuple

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
        base_url: Optional[str] = None,
        **openai_kwargs: Any,
    ) -> None:
        super().__init__(daemon=True)
        self.api_key = api_key
        self.thread_id = thread_id
        self.request_queue = request_queue
        self.result_queue = result_queue
        self.retry_queue = retry_queue

        # Create OpenAI client with optional base_url and extra kwargs
        client_kwargs = {"api_key": api_key}
        if base_url:
            client_kwargs["base_url"] = base_url
        client_kwargs.update(openai_kwargs)
        self.client = OpenAI(**client_kwargs)
        self.running = True
        self.processed_count = 0
        self.failed_count = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.total_tokens = 0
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

        # Extract token usage from response
        self._update_token_usage(result)

        self.result_queue.put(request)

        if request.callback:
            request.callback(result, error=None)

    def _update_token_usage(self, result: Any) -> None:
        """Extract and update token usage from API response.

        Args:
            result: The API response object from OpenAI.
        """
        try:
            # Check if the result has a usage attribute (most OpenAI responses do)
            if hasattr(result, 'usage') and result.usage is not None:
                usage = result.usage
                # Extract token counts
                prompt_tokens = getattr(usage, 'prompt_tokens', 0)
                completion_tokens = getattr(usage, 'completion_tokens', 0)
                total_tokens = getattr(usage, 'total_tokens', 0)

                # Update cumulative counts
                self.prompt_tokens += prompt_tokens
                self.completion_tokens += completion_tokens
                self.total_tokens += total_tokens

                self.logger.debug(
                    "Thread %d: Token usage - prompt: %d, completion: %d, total: %d",
                    self.thread_id,
                    prompt_tokens,
                    completion_tokens,
                    total_tokens,
                )
        except Exception as exc:
            # Don't fail the request if token extraction fails
            self.logger.debug(
                "Thread %d: Failed to extract token usage: %s",
                self.thread_id,
                exc,
            )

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
        enable_auto_exclusion: bool = False,
        failure_rate_threshold: float = 0.8,
        exclusion_time_window: int = 600,
        min_requests_for_exclusion: int = 10,
        warning_success_rate: float = 0.9,
        base_url: Optional[str] = None,
        **openai_kwargs: Any,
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
            enable_auto_exclusion: Enable automatic exclusion of failing keys.
            failure_rate_threshold: Failure rate threshold (0.0-1.0) for exclusion.
            exclusion_time_window: Time window in seconds for failure rate calculation.
            min_requests_for_exclusion: Minimum requests before considering exclusion.
            warning_success_rate: Success rate threshold (0.0-1.0) for warning status.
                Keys with success rate below this are marked as Warning.
            base_url: Optional custom base URL for the OpenAI API client.
                Use this for alternative endpoints like OpenRouter or Azure OpenAI.
            **openai_kwargs: Additional arguments to pass to the OpenAI client
                constructor (e.g., timeout, max_retries).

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

        # OpenAI client configuration
        self.base_url = base_url
        self.openai_kwargs = openai_kwargs

        # Auto-exclusion configuration
        self.enable_auto_exclusion = enable_auto_exclusion
        self.failure_rate_threshold = failure_rate_threshold
        self.exclusion_time_window = exclusion_time_window
        self.min_requests_for_exclusion = min_requests_for_exclusion
        self.warning_success_rate = warning_success_rate

        # Auto-exclusion state
        self.excluded_keys: Set[str] = set()
        self.exclusion_lock = threading.Lock()
        self._metrics_history: Dict[str, Deque[Tuple[datetime, int, int]]] = {}

        self.workers: List[WorkerThread] = []
        self._create_workers()

        self.retry_dispatcher = threading.Thread(
            target=self._retry_dispatcher_loop, daemon=True
        )
        self.retry_dispatcher.start()

        # Start auto-exclusion evaluator if enabled
        self.exclusion_evaluator: Optional[threading.Thread] = None
        if self.enable_auto_exclusion:
            self.exclusion_evaluator = threading.Thread(
                target=self._exclusion_evaluator_loop, daemon=True
            )
            self.exclusion_evaluator.start()
            LOGGER.info("Auto-exclusion enabled (threshold=%.1f%%, window=%ds)",
                       self.failure_rate_threshold * 100,
                       self.exclusion_time_window)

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

        # Initialize OpenAI-compatible API interface
        self.chat = CompatibleChat(self)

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
                    base_url=self.base_url,
                    **self.openai_kwargs,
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
                    "prompt_tokens": worker.prompt_tokens,
                    "completion_tokens": worker.completion_tokens,
                    "total_tokens": worker.total_tokens,
                }
            )

        # Add exclusion information
        with self.exclusion_lock:
            stats["auto_exclusion"] = {
                "enabled": self.enable_auto_exclusion,
                "excluded_keys": list(self.excluded_keys),
                "excluded_count": len(self.excluded_keys),
                "threshold": self.failure_rate_threshold,
                "time_window": self.exclusion_time_window,
                "warning_success_rate": self.warning_success_rate,
            }

        return stats

    def _update_exclusion_metrics(self) -> None:
        """Update metrics history for exclusion evaluation."""
        stats = self.get_statistics()
        current_time = datetime.now()

        with self.exclusion_lock:
            for idx, api_key in enumerate(self.api_keys):
                # Initialize history for new keys
                if api_key not in self._metrics_history:
                    self._metrics_history[api_key] = deque(maxlen=10000)

                # Find workers for this key
                key_workers = [
                    w for w in stats["workers"]
                    if any(worker.api_key == api_key and worker.thread_id == w["thread_id"]
                           for worker in self.workers)
                ]

                total_processed = sum(w["processed"] for w in key_workers)
                total_failed = sum(w["failed"] for w in key_workers)

                # Record current snapshot
                self._metrics_history[api_key].append(
                    (current_time, total_processed, total_failed)
                )

    def _calculate_windowed_failure_rate(
        self, api_key: str
    ) -> Tuple[float, int, int]:
        """Calculate failure rate within the exclusion time window.

        Args:
            api_key: The API key to evaluate.

        Returns:
            Tuple of (failure_rate, total_requests, failed_requests)
        """
        with self.exclusion_lock:
            if api_key not in self._metrics_history or not self._metrics_history[api_key]:
                return (0.0, 0, 0)

            history = self._metrics_history[api_key]
            cutoff_time = datetime.now() - timedelta(seconds=self.exclusion_time_window)

            # Find metrics at the start of the window
            start_metrics = None
            for timestamp, success, failed in history:
                if timestamp >= cutoff_time:
                    start_metrics = (success, failed)
                    break

            if start_metrics is None:
                # All data is within window, use first point
                if history:
                    start_metrics = (history[0][1], history[0][2])
                else:
                    return (0.0, 0, 0)

            # Get latest metrics
            end_metrics = (history[-1][1], history[-1][2])

            # Calculate delta
            success_delta = max(0, end_metrics[0] - start_metrics[0])
            failed_delta = max(0, end_metrics[1] - start_metrics[1])
            total_delta = success_delta + failed_delta

            if total_delta == 0:
                return (0.0, 0, 0)

            failure_rate = failed_delta / total_delta
            return (failure_rate, total_delta, failed_delta)

    def _evaluate_exclusions(self) -> None:
        """Check if any keys should be excluded based on criteria."""
        for api_key in self.api_keys:
            # Skip already excluded keys
            with self.exclusion_lock:
                if api_key in self.excluded_keys:
                    continue

            # Calculate failure rate in the time window
            failure_rate, total_requests, failed_requests = (
                self._calculate_windowed_failure_rate(api_key)
            )

            # Check exclusion criteria
            if (total_requests >= self.min_requests_for_exclusion and
                failure_rate >= self.failure_rate_threshold):
                self._exclude_key(api_key, failure_rate, total_requests, failed_requests)

    def _exclude_key(
        self, api_key: str, failure_rate: float, total_requests: int, failed_requests: int
    ) -> None:
        """Mark an API key as excluded.

        Args:
            api_key: The API key to exclude.
            failure_rate: The calculated failure rate.
            total_requests: Total requests in the evaluation window.
            failed_requests: Failed requests in the evaluation window.
        """
        with self.exclusion_lock:
            if api_key not in self.excluded_keys:
                self.excluded_keys.add(api_key)
                masked_key = api_key[:8] + "..." if len(api_key) > 8 else "***"
                LOGGER.warning(
                    "API key %s EXCLUDED due to high failure rate: %.1f%% "
                    "(%d/%d failed in last %ds)",
                    masked_key,
                    failure_rate * 100,
                    failed_requests,
                    total_requests,
                    self.exclusion_time_window,
                )

    def is_key_excluded(self, api_key: str) -> bool:
        """Check if an API key is excluded.

        Args:
            api_key: The API key to check.

        Returns:
            True if the key is excluded, False otherwise.
        """
        with self.exclusion_lock:
            return api_key in self.excluded_keys

    def restore_excluded_key(self, api_key: str) -> bool:
        """Manually restore an excluded API key and clear its history.

        Args:
            api_key: The API key to restore.

        Returns:
            True if the key was successfully restored, False if it wasn't excluded.
        """
        with self.exclusion_lock:
            if api_key not in self.excluded_keys:
                LOGGER.warning(
                    "Cannot restore key %s: not currently excluded",
                    api_key[:8] + "..." if len(api_key) > 8 else "***"
                )
                return False

            # Remove from excluded set
            self.excluded_keys.remove(api_key)

            # Clear metrics history for this key
            if api_key in self._metrics_history:
                self._metrics_history[api_key].clear()

            masked_key = api_key[:8] + "..." if len(api_key) > 8 else "***"
            LOGGER.info(
                "API key %s RESTORED manually - metrics history cleared, "
                "monitoring restarted",
                masked_key
            )
            return True

    def restore_all_excluded_keys(self) -> int:
        """Restore all excluded API keys and clear their histories.

        Returns:
            Number of keys that were restored.
        """
        with self.exclusion_lock:
            count = len(self.excluded_keys)
            if count == 0:
                return 0

            # Clear all excluded keys and their histories
            for api_key in list(self.excluded_keys):
                self.excluded_keys.remove(api_key)
                if api_key in self._metrics_history:
                    self._metrics_history[api_key].clear()

            LOGGER.info("Restored %d excluded API key(s)", count)
            return count

    def get_excluded_keys_info(self) -> list[dict[str, Any]]:
        """Get detailed information about excluded keys.

        Returns:
            List of dictionaries containing masked key IDs and exclusion info.
        """
        with self.exclusion_lock:
            excluded_info = []
            for api_key in self.excluded_keys:
                masked_key = api_key[:8] + "..." if len(api_key) > 8 else "***"

                # Find key index
                key_index = -1
                try:
                    key_index = self.api_keys.index(api_key)
                except ValueError:
                    pass

                excluded_info.append({
                    "api_key": api_key,  # Full key for internal use
                    "masked_key": masked_key,
                    "key_index": key_index,
                })

            return excluded_info

    def _exclusion_evaluator_loop(self) -> None:
        """Periodically evaluate exclusion criteria."""
        while self.running:
            try:
                self._update_exclusion_metrics()
                self._evaluate_exclusions()
            except Exception as exc:  # pragma: no cover
                LOGGER.error("Exclusion evaluator error: %s", exc)

            time.sleep(5)  # Evaluate every 5 seconds
    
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

        # Stop exclusion evaluator if running
        if self.exclusion_evaluator is not None and self.exclusion_evaluator.is_alive():
            self.exclusion_evaluator.join(timeout=5)
            LOGGER.info("Exclusion evaluator stopped")

        LOGGER.info("OpenAIAPIBalancer shutdown complete")


class CompatibleChatCompletions:
    """OpenAI-compatible chat.completions interface.

    Provides a synchronous create() method that matches OpenAI's API signature
    while internally using the balancer's asynchronous request system.
    """

    def __init__(self, balancer: OpenAIAPIBalancer) -> None:
        """Initialize with a reference to the parent balancer.

        Args:
            balancer: The OpenAIAPIBalancer instance to use for requests.
        """
        self._balancer = balancer

    def create(
        self,
        *,
        messages: List[Dict[str, str]],
        model: str,
        timeout: Optional[float] = None,
        **kwargs: Any,
    ) -> Any:
        """Create a chat completion (synchronous, compatible with OpenAI API).

        This method provides a synchronous interface compatible with OpenAI's API:
            response = balancer.chat.completions.create(
                model="gpt-4",
                messages=[{"role": "user", "content": "Hello"}]
            )

        Args:
            messages: List of message dictionaries with 'role' and 'content'.
            model: The model to use (e.g., "gpt-4", "gpt-3.5-turbo").
            timeout: Maximum time to wait for the response in seconds (default: 60).
            **kwargs: Additional parameters forwarded to OpenAI API (temperature,
                max_tokens, etc.).

        Returns:
            The OpenAI API response object, same as calling OpenAI().chat.completions.create().

        Raises:
            TimeoutError: If the request times out.
            Exception: If the request fails, raises the underlying API error.
        """
        # Handle stream parameter (not yet supported)
        stream = kwargs.get('stream', False)
        if stream:
            raise NotImplementedError(
                "Streaming is not yet supported. Set stream=False or omit the parameter."
            )

        # Submit request to balancer's queue system
        request_id = self._balancer.submit_chat_completion(
            messages=messages,
            model=model,
            **kwargs
        )

        # Wait for result (default 60 seconds if not specified)
        result_request = self._balancer.get_result_by_id(
            request_id,
            timeout=timeout if timeout is not None else 60.0
        )

        if result_request is None:
            raise TimeoutError(
                f"Request {request_id} timed out after {timeout or 60} seconds"
            )

        # Check request status and return result or raise error
        if result_request.status == RequestStatus.SUCCESS:
            return result_request.result
        else:
            # Raise the original error from the API
            if result_request.error:
                raise result_request.error
            else:
                raise Exception(
                    f"Request failed with status: {result_request.status}"
                )


class CompatibleChat:
    """OpenAI-compatible chat interface.

    Provides access to chat completions through the familiar OpenAI API structure:
        balancer.chat.completions.create(...)
    """

    def __init__(self, balancer: OpenAIAPIBalancer) -> None:
        """Initialize with a reference to the parent balancer.

        Args:
            balancer: The OpenAIAPIBalancer instance to use for requests.
        """
        self.completions = CompatibleChatCompletions(balancer)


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
