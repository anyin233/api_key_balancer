#!/usr/bin/env python3
"""Interactive dashboard demo without requiring real API keys.

This demo uses a mock OpenAI client to simulate API responses,
allowing you to see the dashboard in action without spending credits.
"""

import random
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

# Add src to path for local development
import sys

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


class MockOpenAIClient:
    """Mock OpenAI client that simulates various response scenarios."""

    def __init__(self, api_key: str):
        self.api_key = api_key
        self.call_count = 0

        # Simulate different key reliability levels
        self._error_rate = self._get_error_rate(api_key)
        self._response_delay = random.uniform(0.1, 0.5)

    def _get_error_rate(self, api_key: str) -> float:
        """Assign different error rates to different keys for demo."""
        if "best" in api_key:
            return 0.00  # 0% failure rate - best key
        elif "healthy" in api_key:
            return 0.05  # 5% failure rate - healthy keys
        elif "warning" in api_key:
            return 0.20  # 20% failure rate - warning keys
        elif "error" in api_key:
            return 0.90  # 90% failure rate - will be auto-excluded
        else:
            return 0.10  # Default 10% failure rate

    def _should_fail(self) -> bool:
        """Randomly decide if this call should fail based on error rate."""
        return random.random() < self._error_rate

    def _create_success_response(self, content: str) -> MagicMock:
        """Create a mock successful response with realistic token usage."""
        # Simulate realistic token counts (roughly 4 chars per token)
        prompt_tokens = random.randint(10, 50)
        completion_tokens = random.randint(20, 100)
        total_tokens = prompt_tokens + completion_tokens

        response = MagicMock()
        response.choices = [
            MagicMock(
                message=MagicMock(content=content),
                finish_reason="stop",
            )
        ]
        response.id = f"chatcmpl-{random.randint(1000, 9999)}"
        response.model = "gpt-4o-mini"
        response.usage = MagicMock(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
        )
        return response

    @property
    def chat(self):
        """Mock chat completions endpoint."""
        client = self

        class ChatCompletions:
            @staticmethod
            def create(**kwargs):
                client.call_count += 1

                # Simulate network delay
                time.sleep(client._response_delay)

                # Simulate failures
                if client._should_fail():
                    error_messages = [
                        "Rate limit exceeded",
                        "Invalid API key",
                        "Server error (500)",
                        "Timeout error",
                        "Model overloaded",
                    ]
                    raise Exception(
                        f"API Error: {random.choice(error_messages)}"
                    )

                # Return success response
                messages = kwargs.get("messages", [])
                last_message = messages[-1]["content"] if messages else "Hello"
                return client._create_success_response(
                    f"Mock response to: {last_message}"
                )

        return SimpleNamespace(completions=ChatCompletions())

    @property
    def completions(self):
        """Mock completions endpoint."""
        return SimpleNamespace(create=lambda **kwargs: None)

    @property
    def embeddings(self):
        """Mock embeddings endpoint."""
        return SimpleNamespace(create=lambda **kwargs: None)

    @property
    def images(self):
        """Mock images endpoint."""
        return SimpleNamespace(generate=lambda **kwargs: None)

    @property
    def audio(self):
        """Mock audio endpoints."""
        return SimpleNamespace(
            transcriptions=SimpleNamespace(create=lambda **kwargs: None),
            translations=SimpleNamespace(create=lambda **kwargs: None),
        )


def print_banner():
    """Print a welcome banner."""
    banner = """
╔══════════════════════════════════════════════════════════════╗
║                                                              ║
║          API Key Balancer - Dashboard Demo                  ║
║                 (10 Keys Load Test)                          ║
║                                                              ║
║  This demo simulates high-volume API requests with          ║
║  different success rates for each key.                      ║
║                                                              ║
║  Key Performance Simulation (10 Keys):                      ║
║    • 1 BEST:    100% success → OK (green)                   ║
║    • 4 HEALTHY:  95% success → OK (green)                   ║
║    • 3 WARNING:  80% success → WARNING (yellow, <90%)       ║
║    • 2 ERROR:    10% success → EXCLUDED (red, >80% fail)    ║
║                                                              ║
║  Status Thresholds:                                         ║
║    • Warning: Success rate < 90%                            ║
║    • Exclusion: Failure rate ≥ 80% (in 60s window)          ║
║                                                              ║
╚══════════════════════════════════════════════════════════════╝
"""
    print(banner)


def print_instructions():
    """Print usage instructions."""
    instructions = """
📋 What to watch for in the dashboard:

  1. Header - Shows total requests, workers, and pending queue
  2. Status Column - Color-coded health indicators:
     • ✓ OK (green): No failures
     • ⚠ WARNING (yellow): Some failures detected
     • ⚠ ERROR (red): High failure rate detected
     • 🚫 EXCLUDED (red bg): Auto-excluded due to high failure rate
  3. Success Rate - Percentage of successful requests
  4. Last Error - Most recent error message and timing
  5. Footer - Alerts for unhealthy/excluded keys

📌 What will happen:
  • 2 error keys will fail ~90% of requests
  • After ~10 requests in 60s window, error keys will be AUTO-EXCLUDED
  • Once excluded, they are permanently disabled (shown in red)
  • Watch the footer for exclusion notification!
  • High request volume (15 req/sec) to quickly trigger exclusion

💡 Tips:
  • The dashboard updates every second
  • Auto-exclusion checks run every 5 seconds
  • Observe load distribution across 10 keys
  • Press Ctrl+C to stop the demo

Starting in 3 seconds...
"""
    print(instructions)
    time.sleep(3)


def main():
    """Run the interactive dashboard demo."""
    print_banner()
    print_instructions()

    # Import after banner to avoid slow startup
    from api_key_balancer import OpenAIAPIBalancer

    # Create mock API keys with different reliability (10 keys total)
    api_keys = [
        "sk-demo-key-00-best",       # 1 best: 0% failure
        "sk-demo-key-01-healthy",    # 4 healthy: 5% failure
        "sk-demo-key-02-healthy",
        "sk-demo-key-03-healthy",
        "sk-demo-key-04-healthy",
        "sk-demo-key-05-warning",    # 3 warning: 20% failure
        "sk-demo-key-06-warning",
        "sk-demo-key-07-warning",
        "sk-demo-key-08-error",      # 2 error: 90% failure (will be excluded)
        "sk-demo-key-09-error",
    ]

    # Patch the OpenAI client with our mock
    with patch(
        "api_key_balancer.balancer.OpenAI",
        side_effect=MockOpenAIClient,
    ):
        # Initialize balancer with dashboard and auto-exclusion
        balancer = OpenAIAPIBalancer(
            api_keys=api_keys,
            enable_dashboard=True,
            dashboard_refresh_rate=1.0,
            threads_per_key=1,  # One thread per key for clarity
            enable_auto_exclusion=True,
            failure_rate_threshold=0.80,  # 80% failure rate threshold
            exclusion_time_window=60,      # 60 second observation window
            min_requests_for_exclusion=10, # Need at least 10 requests
            warning_success_rate=0.90,     # 90% success rate threshold for warning
        )

        try:
            print("\n🚀 Dashboard started! Submitting requests...\n")

            # Continuously submit requests to generate activity
            request_count = 0
            messages_pool = [
                "Hello, how are you?",
                "Tell me a joke",
                "What is the weather like?",
                "Explain quantum computing",
                "Write a haiku",
                "Translate hello to Spanish",
                "What is 2+2?",
                "Recommend a book",
            ]

            while True:
                # Submit a larger batch of requests (more frequent)
                for _ in range(15):  # Increased from 5 to 15
                    message = random.choice(messages_pool)
                    balancer.submit_chat_completion(
                        messages=[{"role": "user", "content": message}],
                        model="gpt-4o-mini",
                        max_retries=2,
                    )
                    request_count += 1

                # Shorter wait between batches
                time.sleep(1)  # Reduced from 2 to 1 second

                # After enough requests, slow down a bit
                if request_count > 100:
                    time.sleep(2)

        except KeyboardInterrupt:
            print("\n\n⏹️  Stopping demo...")
            print("📊 Fetching final statistics...\n")

            # Show final stats
            stats = balancer.get_statistics()
            print(f"Total Requests Submitted: {stats['total_requests']}")
            print(f"Pending in Queue: {stats['pending_requests']}")
            print(f"Completed Results: {stats['completed_results']}")
            print(f"Retrying: {stats['retry_requests']}")
            print("\nPer-Worker Statistics:")
            for worker in stats["workers"]:
                print(
                    f"  Worker {worker['thread_id']}: "
                    f"{worker['processed']} processed, "
                    f"{worker['failed']} failed"
                )

        finally:
            # Graceful shutdown
            print("\n🛑 Shutting down balancer...")
            balancer.shutdown(wait=False)
            print("✅ Demo complete!\n")


if __name__ == "__main__":
    # Check if rich is installed
    try:
        import rich
    except ImportError:
        print(
            "❌ Error: This demo requires the 'rich' library.\n"
            "Install it with: uv add rich\n"
            "Or: pip install rich"
        )
        sys.exit(1)

    main()
