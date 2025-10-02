#!/usr/bin/env python3
"""Test script for balancer with real OpenRouter API keys.

This script tests the balancer with 3 real API keys from api_keys.txt,
using OpenRouter as the endpoint and deepseek/deepseek-v3.2-exp as the model.

Expected behavior:
1. Load balancing across 3 API keys
2. Automatic retry on failures
3. Token usage tracking
4. Statistics reporting
5. OpenAI-compatible API interface
"""

import sys
import time
from pathlib import Path

# Add src to path for local development
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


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


def test_basic_request(balancer):
    """Test 1: Basic single request."""
    print("\n" + "=" * 70)
    print("Test 1: Basic Single Request")
    print("=" * 70)

    try:
        response = balancer.chat.completions.create(
            model="deepseek/deepseek-v3.2-exp",
            messages=[{"role": "user", "content": "Say 'Hello' in one word."}],
            timeout=30
        )

        print(f"✓ Request successful")
        print(f"  Response: {response.choices[0].message.content}")
        print(f"  Model: {response.model}")
        if hasattr(response, 'usage') and response.usage:
            print(f"  Tokens: {response.usage.total_tokens} "
                  f"(prompt: {response.usage.prompt_tokens}, "
                  f"completion: {response.usage.completion_tokens})")
        return True
    except Exception as e:
        print(f"✗ Request failed: {e}")
        return False


def test_multiple_requests(balancer, count=5):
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
        print(f"\n  Request {i}/{count}: {question}")
        try:
            response = balancer.chat.completions.create(
                model="deepseek/deepseek-v3.2-exp",
                messages=[{"role": "user", "content": question}],
                timeout=60  # Increased timeout
            )
            print(f"    ✓ Response: {response.choices[0].message.content[:60]}...")
            if hasattr(response, 'usage') and response.usage:
                tokens = response.usage.total_tokens
                total_tokens += tokens
                print(f"    Tokens: {tokens}")
            success_count += 1
        except Exception as e:
            print(f"    ✗ Failed: {e}")

    print(f"\n  Summary: {success_count}/{count} requests successful")
    if total_tokens > 0:
        print(f"  Total tokens: {total_tokens}")
    return success_count == count


def test_parameters(balancer):
    """Test 3: Request with custom parameters."""
    print("\n" + "=" * 70)
    print("Test 3: Request with Custom Parameters")
    print("=" * 70)

    try:
        response = balancer.chat.completions.create(
            model="deepseek/deepseek-v3.2-exp",
            messages=[
                {"role": "system", "content": "You are a helpful assistant."},
                {"role": "user", "content": "Write a haiku about coding."}
            ],
            temperature=0.8,
            max_tokens=100,
            timeout=30
        )

        print(f"✓ Request successful")
        print(f"  Response:\n{response.choices[0].message.content}")
        if hasattr(response, 'usage') and response.usage:
            print(f"  Tokens: {response.usage.total_tokens}")
        return True
    except Exception as e:
        print(f"✗ Request failed: {e}")
        return False


def test_concurrent_requests(balancer):
    """Test 4: Rapid concurrent requests to test queueing."""
    print("\n" + "=" * 70)
    print("Test 4: Concurrent Requests (Queue System)")
    print("=" * 70)

    # Submit multiple requests rapidly using old API
    request_ids = []
    for i in range(6):
        req_id = balancer.submit_chat_completion(
            model="deepseek/deepseek-v3.2-exp",
            messages=[{"role": "user", "content": f"Count to {i+1}"}],
        )
        request_ids.append(req_id)
        print(f"  Submitted request {i+1}: {req_id}")

    # Wait for results
    print("\n  Waiting for results...")
    success_count = 0
    for i, req_id in enumerate(request_ids, 1):
        result = balancer.get_result_by_id(req_id, timeout=45)
        if result and result.status.value == "success":
            print(f"    ✓ Request {i} completed")
            success_count += 1
        else:
            print(f"    ✗ Request {i} failed or timed out")

    print(f"\n  Summary: {success_count}/{len(request_ids)} requests successful")
    return success_count == len(request_ids)


def test_statistics(balancer):
    """Test 5: Check statistics reporting."""
    print("\n" + "=" * 70)
    print("Test 5: Statistics Reporting")
    print("=" * 70)

    stats = balancer.get_statistics()

    print(f"  Total requests: {stats['total_requests']}")
    print(f"  Pending: {stats['pending_requests']}")
    print(f"  Completed: {stats['completed_results']}")
    print(f"  Workers: {len(stats['workers'])}")

    print(f"\n  Per-worker statistics:")
    for worker in stats['workers']:
        print(f"    Worker {worker['thread_id']}:")
        print(f"      Processed: {worker['processed']}")
        print(f"      Failed: {worker['failed']}")
        if 'total_tokens' in worker:
            print(f"      Tokens: {worker['total_tokens']}")

    if 'auto_exclusion' in stats:
        print(f"\n  Auto-exclusion:")
        print(f"    Enabled: {stats['auto_exclusion']['enabled']}")
        print(f"    Excluded keys: {len(stats['auto_exclusion']['excluded_keys'])}")

    return True


def main():
    """Run all tests."""
    print("=" * 70)
    print("API Key Balancer - OpenRouter Integration Test")
    print("Model: deepseek/deepseek-v3.2-exp")
    print("=" * 70)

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
        threads_per_key=1,  # 1 thread per key for clarity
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
        results['basic'] = test_basic_request(balancer)
        time.sleep(1)

        results['multiple'] = test_multiple_requests(balancer, count=5)
        time.sleep(1)

        results['parameters'] = test_parameters(balancer)
        time.sleep(1)

        results['concurrent'] = test_concurrent_requests(balancer)
        time.sleep(1)

        results['statistics'] = test_statistics(balancer)

    except KeyboardInterrupt:
        print("\n\n⚠️  Tests interrupted by user")
    finally:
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
        sys.exit(0)
    else:
        print(f"\n⚠️  {total - passed} test(s) failed")
        sys.exit(1)


if __name__ == "__main__":
    main()
