#!/usr/bin/env python3
"""Test script for balancer with real OpenRouter API keys with detailed logging.

This script tests the balancer and logs all requests and responses to a file.
"""

import json
import sys
import time
from datetime import datetime
from pathlib import Path

# Add src to path for local development
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


class RequestLogger:
    """Logger for recording all API requests and responses."""

    def __init__(self, log_file: str = "openrouter_test_log.json"):
        """Initialize logger with output file."""
        self.log_file = Path(__file__).parent.parent / log_file
        self.requests = []
        self.start_time = datetime.now()

    def log_request(
        self,
        test_name: str,
        request_number: int,
        model: str,
        messages: list,
        response: any = None,
        error: str = None,
        duration: float = None,
        **kwargs
    ):
        """Log a single request/response pair."""
        entry = {
            "timestamp": datetime.now().isoformat(),
            "test_name": test_name,
            "request_number": request_number,
            "request": {
                "model": model,
                "messages": messages,
                "parameters": kwargs,
            },
        }

        if response:
            entry["response"] = {
                "content": response.choices[0].message.content,
                "model": response.model,
                "finish_reason": response.choices[0].finish_reason,
            }
            if hasattr(response, "usage") and response.usage:
                entry["response"]["usage"] = {
                    "prompt_tokens": response.usage.prompt_tokens,
                    "completion_tokens": response.usage.completion_tokens,
                    "total_tokens": response.usage.total_tokens,
                }
            entry["status"] = "success"
        elif error:
            entry["status"] = "error"
            entry["error"] = error
        else:
            entry["status"] = "unknown"

        if duration is not None:
            entry["duration_seconds"] = round(duration, 3)

        self.requests.append(entry)
        return entry

    def save(self):
        """Save all logged requests to file."""
        log_data = {
            "test_session": {
                "start_time": self.start_time.isoformat(),
                "end_time": datetime.now().isoformat(),
                "total_requests": len(self.requests),
                "successful_requests": sum(
                    1 for r in self.requests if r.get("status") == "success"
                ),
                "failed_requests": sum(
                    1 for r in self.requests if r.get("status") == "error"
                ),
            },
            "requests": self.requests,
        }

        with open(self.log_file, "w", encoding="utf-8") as f:
            json.dump(log_data, f, indent=2, ensure_ascii=False)

        print(f"\n📝 Log saved to: {self.log_file}")
        return self.log_file


def load_api_keys(file_path: str = "api_keys.txt") -> list[str]:
    """Load API keys from file."""
    keys_file = Path(__file__).parent.parent / file_path
    if not keys_file.exists():
        raise FileNotFoundError(f"API keys file not found: {keys_file}")

    with open(keys_file, "r") as f:
        keys = [line.strip() for line in f if line.strip()]

    if not keys:
        raise ValueError("No API keys found in file")

    print(f"✓ Loaded {len(keys)} API keys from {file_path}")
    return keys


def test_basic_request(balancer, logger):
    """Test 1: Basic single request."""
    print("\n" + "=" * 70)
    print("Test 1: Basic Single Request")
    print("=" * 70)

    messages = [{"role": "user", "content": "Say 'Hello' in one word."}]
    model = "deepseek/deepseek-v3.2-exp"

    try:
        start = time.time()
        response = balancer.chat.completions.create(
            model=model, messages=messages, timeout=60
        )
        duration = time.time() - start

        logger.log_request(
            test_name="basic_request",
            request_number=1,
            model=model,
            messages=messages,
            response=response,
            duration=duration,
        )

        print(f"✓ Request successful ({duration:.2f}s)")
        print(f"  Response: {response.choices[0].message.content}")
        print(f"  Model: {response.model}")
        if hasattr(response, "usage") and response.usage:
            print(
                f"  Tokens: {response.usage.total_tokens} "
                f"(prompt: {response.usage.prompt_tokens}, "
                f"completion: {response.usage.completion_tokens})"
            )
        return True
    except Exception as e:
        duration = time.time() - start if "start" in locals() else None
        logger.log_request(
            test_name="basic_request",
            request_number=1,
            model=model,
            messages=messages,
            error=str(e),
            duration=duration,
        )
        print(f"✗ Request failed: {e}")
        return False


def test_multiple_requests(balancer, logger, count=5):
    """Test 2: Multiple requests to test load balancing."""
    print("\n" + "=" * 70)
    print(f"Test 2: Multiple Requests (n={count})")
    print("=" * 70)

    questions = [
        "What is 2+2?",
        "What color is the sky?",
        "Name a fruit.",
        "What is Python?",
        "Say 'test' backwards.",
    ]

    success_count = 0
    total_tokens = 0

    for i, question in enumerate(questions[:count], 1):
        messages = [{"role": "user", "content": question}]
        model = "deepseek/deepseek-v3.2-exp"

        print(f"\n  Request {i}/{count}: {question}")
        try:
            start = time.time()
            response = balancer.chat.completions.create(
                model=model, messages=messages, timeout=60
            )
            duration = time.time() - start

            logger.log_request(
                test_name="multiple_requests",
                request_number=i,
                model=model,
                messages=messages,
                response=response,
                duration=duration,
            )

            print(
                f"    ✓ Response ({duration:.2f}s): {response.choices[0].message.content[:60]}..."
            )
            if hasattr(response, "usage") and response.usage:
                tokens = response.usage.total_tokens
                total_tokens += tokens
                print(f"    Tokens: {tokens}")
            success_count += 1
        except Exception as e:
            duration = time.time() - start if "start" in locals() else None
            logger.log_request(
                test_name="multiple_requests",
                request_number=i,
                model=model,
                messages=messages,
                error=str(e),
                duration=duration,
            )
            print(f"    ✗ Failed: {e}")

    print(f"\n  Summary: {success_count}/{count} requests successful")
    if total_tokens > 0:
        print(f"  Total tokens: {total_tokens}")
    return success_count == count


def test_parameters(balancer, logger):
    """Test 3: Request with custom parameters."""
    print("\n" + "=" * 70)
    print("Test 3: Request with Custom Parameters")
    print("=" * 70)

    messages = [
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Write a haiku about coding."},
    ]
    model = "deepseek/deepseek-v3.2-exp"
    params = {"temperature": 0.8, "max_tokens": 100}

    try:
        start = time.time()
        response = balancer.chat.completions.create(
            model=model, messages=messages, timeout=60, **params
        )
        duration = time.time() - start

        logger.log_request(
            test_name="parameters",
            request_number=1,
            model=model,
            messages=messages,
            response=response,
            duration=duration,
            **params,
        )

        print(f"✓ Request successful ({duration:.2f}s)")
        print(f"  Response:\n{response.choices[0].message.content}")
        if hasattr(response, "usage") and response.usage:
            print(f"  Tokens: {response.usage.total_tokens}")
        return True
    except Exception as e:
        duration = time.time() - start if "start" in locals() else None
        logger.log_request(
            test_name="parameters",
            request_number=1,
            model=model,
            messages=messages,
            error=str(e),
            duration=duration,
            **params,
        )
        print(f"✗ Request failed: {e}")
        return False


def test_concurrent_requests(balancer, logger):
    """Test 4: Rapid concurrent requests to test queueing."""
    print("\n" + "=" * 70)
    print("Test 4: Concurrent Requests (Queue System)")
    print("=" * 70)

    # Submit multiple requests rapidly using old API
    request_ids = []
    request_data = []

    for i in range(6):
        messages = [{"role": "user", "content": f"Count to {i+1}"}]
        model = "deepseek/deepseek-v3.2-exp"

        req_id = balancer.submit_chat_completion(model=model, messages=messages)
        request_ids.append(req_id)
        request_data.append({"messages": messages, "model": model})
        print(f"  Submitted request {i+1}: {req_id}")

    # Wait for results
    print("\n  Waiting for results...")
    success_count = 0

    for i, (req_id, req_info) in enumerate(zip(request_ids, request_data), 1):
        start = time.time()
        result = balancer.get_result_by_id(req_id, timeout=60)
        duration = time.time() - start

        if result and result.status.value == "success":
            logger.log_request(
                test_name="concurrent_requests",
                request_number=i,
                model=req_info["model"],
                messages=req_info["messages"],
                response=result.result,
                duration=duration,
            )
            print(f"    ✓ Request {i} completed ({duration:.2f}s)")
            success_count += 1
        else:
            error_msg = str(result.error) if result and result.error else "Timeout"
            logger.log_request(
                test_name="concurrent_requests",
                request_number=i,
                model=req_info["model"],
                messages=req_info["messages"],
                error=error_msg,
                duration=duration,
            )
            print(f"    ✗ Request {i} failed or timed out")

    print(f"\n  Summary: {success_count}/{len(request_ids)} requests successful")
    return success_count == len(request_ids)


def test_conversation(balancer, logger):
    """Test 5: Multi-turn conversation."""
    print("\n" + "=" * 70)
    print("Test 5: Multi-turn Conversation")
    print("=" * 70)

    model = "deepseek/deepseek-v3.2-exp"
    conversation = [
        {"role": "system", "content": "You are a helpful math tutor."},
    ]

    # Turn 1
    conversation.append({"role": "user", "content": "What is 15 + 27?"})
    try:
        start = time.time()
        response = balancer.chat.completions.create(
            model=model, messages=conversation.copy(), timeout=60
        )
        duration = time.time() - start

        assistant_msg = response.choices[0].message.content
        conversation.append({"role": "assistant", "content": assistant_msg})

        logger.log_request(
            test_name="conversation",
            request_number=1,
            model=model,
            messages=conversation[:-1],  # Without assistant response
            response=response,
            duration=duration,
        )

        print(f"  Turn 1 ({duration:.2f}s):")
        print(f"    User: {conversation[-2]['content']}")
        print(f"    Assistant: {assistant_msg[:60]}...")
    except Exception as e:
        logger.log_request(
            test_name="conversation",
            request_number=1,
            model=model,
            messages=conversation,
            error=str(e),
        )
        print(f"  ✗ Turn 1 failed: {e}")
        return False

    # Turn 2
    conversation.append({"role": "user", "content": "Now multiply that by 2"})
    try:
        start = time.time()
        response = balancer.chat.completions.create(
            model=model, messages=conversation.copy(), timeout=60
        )
        duration = time.time() - start

        assistant_msg = response.choices[0].message.content
        conversation.append({"role": "assistant", "content": assistant_msg})

        logger.log_request(
            test_name="conversation",
            request_number=2,
            model=model,
            messages=conversation[:-1],
            response=response,
            duration=duration,
        )

        print(f"  Turn 2 ({duration:.2f}s):")
        print(f"    User: {conversation[-2]['content']}")
        print(f"    Assistant: {assistant_msg[:60]}...")
        return True
    except Exception as e:
        logger.log_request(
            test_name="conversation",
            request_number=2,
            model=model,
            messages=conversation,
            error=str(e),
        )
        print(f"  ✗ Turn 2 failed: {e}")
        return False


def test_statistics(balancer):
    """Test 6: Check statistics reporting."""
    print("\n" + "=" * 70)
    print("Test 6: Statistics Reporting")
    print("=" * 70)

    stats = balancer.get_statistics()

    print(f"  Total requests: {stats['total_requests']}")
    print(f"  Pending: {stats['pending_requests']}")
    print(f"  Completed: {stats['completed_results']}")
    print(f"  Workers: {len(stats['workers'])}")

    print(f"\n  Per-worker statistics:")
    for worker in stats["workers"]:
        print(f"    Worker {worker['thread_id']}:")
        print(f"      Processed: {worker['processed']}")
        print(f"      Failed: {worker['failed']}")
        if "total_tokens" in worker:
            print(f"      Tokens: {worker['total_tokens']}")

    if "auto_exclusion" in stats:
        print(f"\n  Auto-exclusion:")
        print(f"    Enabled: {stats['auto_exclusion']['enabled']}")
        print(f"    Excluded keys: {len(stats['auto_exclusion']['excluded_keys'])}")

    return True


def main():
    """Run all tests with logging."""
    print("=" * 70)
    print("API Key Balancer - OpenRouter Integration Test (With Logging)")
    print("Model: deepseek/deepseek-v3.2-exp")
    print("=" * 70)

    # Initialize logger
    logger = RequestLogger()

    # Load API keys
    try:
        api_keys = load_api_keys()
    except Exception as e:
        print(f"✗ Error loading API keys: {e}")
        sys.exit(1)

    # Initialize balancer
    print(f"\nInitializing balancer with {len(api_keys)} keys...")
    from api_key_balancer import OpenAIAPIBalancer

    balancer = OpenAIAPIBalancer(
        api_keys=api_keys,
        base_url="https://openrouter.ai/api/v1",
        threads_per_key=1,
        enable_auto_exclusion=True,
        failure_rate_threshold=0.75,
        exclusion_time_window=120,
        min_requests_for_exclusion=3,
        warning_success_rate=0.90,
    )
    print("✓ Balancer initialized")

    # Run tests
    results = {}

    try:
        results["basic"] = test_basic_request(balancer, logger)
        time.sleep(1)

        results["multiple"] = test_multiple_requests(balancer, logger, count=5)
        time.sleep(1)

        results["parameters"] = test_parameters(balancer, logger)
        time.sleep(1)

        results["concurrent"] = test_concurrent_requests(balancer, logger)
        time.sleep(1)

        results["conversation"] = test_conversation(balancer, logger)
        time.sleep(1)

        results["statistics"] = test_statistics(balancer)

    except KeyboardInterrupt:
        print("\n\n⚠️  Tests interrupted by user")
    finally:
        # Save logs
        print("\n" + "=" * 70)
        print("Saving logs...")
        log_file = logger.save()

        # Show log summary
        print(f"\n📊 Log Summary:")
        print(f"  Total requests logged: {len(logger.requests)}")
        print(
            f"  Successful: {sum(1 for r in logger.requests if r.get('status') == 'success')}"
        )
        print(
            f"  Failed: {sum(1 for r in logger.requests if r.get('status') == 'error')}"
        )

        # Shutdown
        print("\n" + "=" * 70)
        print("Shutting down balancer...")
        balancer.shutdown(wait=False)
        print("✓ Balancer shut down")

    # Summary
    print("\n" + "=" * 70)
    print("Test Summary")
    print("=" * 70)

    for test_name, result in results.items():
        status = "✓ PASS" if result else "✗ FAIL"
        print(f"  {test_name.capitalize():20} {status}")

    passed = sum(results.values())
    total = len(results)
    print(f"\nTotal: {passed}/{total} tests passed")

    if passed == total:
        print("\n🎉 All tests passed!")
        print(f"📝 Detailed log available at: {log_file}")
        sys.exit(0)
    else:
        print(f"\n⚠️  {total - passed} test(s) failed")
        print(f"📝 Detailed log available at: {log_file}")
        sys.exit(1)


if __name__ == "__main__":
    main()
