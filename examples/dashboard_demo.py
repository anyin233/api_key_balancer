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
        if "key-1" in api_key:
            return 0.05  # 5% failure rate - healthy key
        elif "key-2" in api_key:
            return 0.20  # 20% failure rate - somewhat problematic
        elif "key-3" in api_key:
            return 0.60  # 60% failure rate - unhealthy key
        else:
            return 0.10  # Default 10% failure rate

    def _should_fail(self) -> bool:
        """Randomly decide if this call should fail based on error rate."""
        return random.random() < self._error_rate

    def _create_success_response(self, content: str) -> MagicMock:
        """Create a mock successful response."""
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
            prompt_tokens=10,
            completion_tokens=20,
            total_tokens=30,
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
║                                                              ║
║  This demo simulates API requests with different success    ║
║  rates for each key to demonstrate the dashboard features.  ║
║                                                              ║
║  Key Performance Simulation:                                ║
║    • key-1: ~95% success (healthy)                          ║
║    • key-2: ~80% success (some issues)                      ║
║    • key-3: ~40% success (unhealthy - will trigger alert)   ║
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
  3. Success Rate - Percentage of successful requests
  4. Last Error - Most recent error message and timing
  5. Footer - Alerts for unhealthy keys

📌 Tips:
  • The dashboard updates every second
  • Requests are continuously submitted in the background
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

    # Create mock API keys with different reliability
    api_keys = [
        "sk-demo-key-1-healthy",
        "sk-demo-key-2-warning",
        "sk-demo-key-3-error",
    ]

    # Patch the OpenAI client with our mock
    with patch(
        "api_key_balancer.balancer.OpenAI",
        side_effect=MockOpenAIClient,
    ):
        # Initialize balancer with dashboard
        balancer = OpenAIAPIBalancer(
            api_keys=api_keys,
            enable_dashboard=True,
            dashboard_refresh_rate=1.0,
            threads_per_key=1,  # One thread per key for clarity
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
                # Submit a batch of requests
                for _ in range(5):
                    message = random.choice(messages_pool)
                    balancer.submit_chat_completion(
                        messages=[{"role": "user", "content": message}],
                        model="gpt-4o-mini",
                        max_retries=2,
                    )
                    request_count += 1

                # Wait a bit before next batch
                time.sleep(2)

                # After enough requests, slow down
                if request_count > 30:
                    time.sleep(5)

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
