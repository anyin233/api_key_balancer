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
║          API Key Balancer - Web Dashboard Demo              ║
║                                                              ║
║  This demo simulates API requests with different success    ║
║  rates for each key to demonstrate the web dashboard.       ║
║                                                              ║
║  Key Performance Simulation:                                ║
║    • key-1: ~95% success (healthy)                          ║
║    • key-2: ~80% success (some issues)                      ║
║    • key-3: ~40% success (unhealthy - will trigger alert)   ║
║    • key-4: 100% success (best key we want)
║                                                              ║
╚══════════════════════════════════════════════════════════════╝
"""
    print(banner)


def print_instructions():
    """Print usage instructions."""
    instructions = """
📋 What to watch for in the web dashboard:

  1. Header - Shows total requests, workers, and pending queue
  2. Status Cards - Color-coded for each API key:
     • Green: Healthy (high success rate)
     • Orange: Warning (some failures)
     • Red: Error (high failure rate)
  3. Metrics - Real-time stats for each key:
     • Total requests processed
     • Successful vs failed requests
     • Success rate percentage with progress bar
  4. Alert Banner - Appears when keys have high error rates
  5. Footer - Connection status and last update time

📌 Tips:
  • The dashboard updates automatically every second
  • Requests are continuously submitted in the background
  • Open multiple browser tabs to test WebSocket connections
  • Press Ctrl+C to stop the demo

🌐 Starting web server...
"""
    print(instructions)


def main():
    """Run the interactive web dashboard demo."""
    print_banner()
    print_instructions()

    # Import after banner to avoid slow startup
    from api_key_balancer import OpenAIAPIBalancer

    # Create mock API keys with different reliability
    api_keys = [
        "sk-demo-key-1-healthy",
        "sk-demo-key-2-warning",
        "sk-demo-key-3-error",
        "sk-demo-key-4-best"
    ]

    # Patch the OpenAI client with our mock
    with patch(
        "api_key_balancer.balancer.OpenAI",
        side_effect=MockOpenAIClient,
    ):
        # Initialize balancer with web dashboard
        balancer = OpenAIAPIBalancer(
            api_keys=api_keys,
            enable_web_dashboard=True,
            web_dashboard_host="127.0.0.1",
            web_dashboard_port=8000,
            dashboard_refresh_rate=1.0,
            threads_per_key=1,  # One thread per key for clarity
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
