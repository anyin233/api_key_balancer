"""Example demonstrating the real-time dashboard feature."""

import os
import time
from pathlib import Path

# Add src to path for local development
import sys

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from api_key_balancer import OpenAIAPIBalancer


def main():
    """Demonstrates the dashboard with mock API keys."""

    # You can use real API keys or mock keys for testing
    api_keys = [
        os.getenv("OPENAI_API_KEY_1", "sk-test-key-1"),
        os.getenv("OPENAI_API_KEY_2", "sk-test-key-2"),
        os.getenv("OPENAI_API_KEY_3", "sk-test-key-3"),
    ]

    print("Starting API Key Balancer with dashboard...")
    print("Press Ctrl+C to stop\n")

    # Initialize balancer with dashboard enabled
    balancer = OpenAIAPIBalancer(
        api_keys=api_keys,
        enable_dashboard=True,  # Enable the dashboard
        dashboard_refresh_rate=1.0,  # Update every second
        threads_per_key=1,  # One thread per key for clarity
    )

    try:
        # Submit some sample requests
        print("Submitting requests...")

        for i in range(10):
            balancer.submit_chat_completion(
                messages=[
                    {"role": "user", "content": f"Test message {i}"}
                ],
                model="gpt-4o-mini",
            )
            time.sleep(0.5)  # Stagger requests

        print("Requests submitted. Dashboard is running...")
        print("Watch the dashboard for real-time updates.\n")

        # Keep the dashboard running for a while
        time.sleep(30)

    except KeyboardInterrupt:
        print("\nStopping...")

    finally:
        # Shutdown gracefully
        balancer.shutdown()
        print("Dashboard stopped.")


if __name__ == "__main__":
    main()
