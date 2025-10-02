#!/usr/bin/env python3
"""Interactive web dashboard demo without requiring real API keys.

This demo uses a mock OpenAI client to simulate API responses,
allowing you to see the web-based dashboard in action without spending credits.
The demo starts a web server that can be accessed via browser.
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
            return 0.05  # 5% failure rate - healthy key
        elif "warning" in api_key:
            return 0.20  # 20% failure rate - somewhat problematic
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
║          API Key Balancer - Web Dashboard Demo              ║
║                 (10 Keys Load Test)                          ║
║                                                              ║
║  This demo simulates high-volume API requests with          ║
║  different success rates for each key.                      ║
║                                                              ║
║  Key Performance Simulation (10 Keys):                      ║
║    • 1 BEST:    100% success → ✓ OK (green)                 ║
║    • 4 HEALTHY:  95% success → ✓ OK (green)                 ║
║    • 3 WARNING:  80% success → ⚠ WARNING (orange, <90%)     ║
║    • 2 ERROR:    10% success → 🚫 EXCLUDED (gray, >75% fail)║
║                                                              ║
║  Status Thresholds:                                         ║
║    • Warning: Success rate < 90%                            ║
║    • Exclusion: Failure rate ≥ 75% (in 120s window)         ║
║                                                              ║
╚══════════════════════════════════════════════════════════════╝
"""
    print(banner)


def print_instructions():
    """Print usage instructions."""
    instructions = """
📋 What to watch for in the web dashboard:

  1. Auto-Exclusion Config Panel (NEW!) - Shows:
     • Auto-exclusion status (Enabled/Disabled)
     • Failure rate threshold (75%)
     • Time window for evaluation (120s)
     • Count of excluded keys
  2. Header - Shows total requests, workers, and pending queue
  3. Keys Table (10 rows) - Shows all API keys in list format:
     • Status badges: ✓ OK / ⚠ Warning / ⚠ Error / 🚫 EXCLUDED
     • Total, Success, Failed request counts
     • Success Rate percentage
     • Actions column with Restore button
  4. Alert Banner - Shows excluded keys prominently (auto-hides after 5s)
  5. Footer - Connection status and last update time

📌 What will happen:
  • 2 error keys will fail ~90% of requests
  • After ~15 requests in 120s window, error keys will be EXCLUDED
  • Excluded rows will turn gray and faded in the table
  • "🔄 Restore" button will appear in the Actions column
  • The system continues working with 8 remaining healthy keys!
  • High request volume (15 req/sec) to quickly trigger exclusion

💡 Interactive features to try:
  • Click "🔄 Restore" button to manually re-enable excluded keys
  • Click "🔄 Restore All Excluded Keys" to restore all at once
  • Restoring clears failure history and restarts monitoring
  • Use time window selector (5m/10m/30m/1h/etc.) for different views
  • Use sort selector to organize by total/success/failed/rate
  • The dashboard updates automatically every second
  • Auto-exclusion checks run every 5 seconds

⌨️ Press Ctrl+C to stop the demo

🌐 Starting web server...
"""
    print(instructions)


def main():
    """Run the interactive web dashboard demo."""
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
        # Initialize balancer with web dashboard and auto-exclusion
        balancer = OpenAIAPIBalancer(
            api_keys=api_keys,
            enable_web_dashboard=True,
            web_dashboard_host="127.0.0.1",
            web_dashboard_port=8000,
            dashboard_refresh_rate=1.0,
            threads_per_key=1,  # One thread per key for clarity
            enable_auto_exclusion=True,
            failure_rate_threshold=0.75,   # 75% failure rate threshold
            exclusion_time_window=120,     # 120 second observation window
            min_requests_for_exclusion=15, # Need at least 15 requests
            warning_success_rate=0.90,     # 90% success rate threshold for warning
        )

        try:
            print("✅ Web dashboard is now running!\n")
            print("   Open http://127.0.0.1:8000 in your browser\n")
            print("🚀 Submitting requests to generate activity...\n")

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
                "How does photosynthesis work?",
                "What is the meaning of life?",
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
            print("\n🛑 Shutting down balancer and web server...")
            balancer.shutdown(wait=False)
            print("✅ Demo complete!\n")


if __name__ == "__main__":
    # Check if required libraries are installed
    try:
        import fastapi
        import uvicorn
        import websockets
    except ImportError as e:
        missing_lib = str(e).split("'")[1] if "'" in str(e) else "required library"
        print(
            f"❌ Error: This demo requires FastAPI, uvicorn, and websockets.\n"
            f"   Missing: {missing_lib}\n\n"
            "Install with: uv add fastapi uvicorn[standard] websockets\n"
            "Or: pip install fastapi uvicorn[standard] websockets"
        )
        sys.exit(1)

    main()
