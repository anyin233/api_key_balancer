#!/usr/bin/env python3
"""Example showing how to migrate from OpenAI client to API Key Balancer.

This example shows a side-by-side comparison of code using OpenAI client
vs. code using the balancer with the same API.
"""

import os
import sys
from pathlib import Path

# Add src to path for local development
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


def example_with_openai():
    """Example using standard OpenAI client."""
    print("=" * 70)
    print("Example 1: Using Standard OpenAI Client")
    print("=" * 70)
    print()

    # Check if API key is available
    if not os.getenv("OPENAI_API_KEY"):
        print("⚠️  OPENAI_API_KEY not set - skipping OpenAI example")
        print()
        return

    from openai import OpenAI

    # Initialize OpenAI client
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

    # Make a request
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": "You are a helpful assistant."},
            {"role": "user", "content": "Say hello in 5 words or less."}
        ],
        temperature=0.7,
        max_tokens=50
    )

    print(f"Response: {response.choices[0].message.content}")
    print(f"Tokens used: {response.usage.total_tokens}")
    print()


def example_with_balancer():
    """Example using API Key Balancer (same code structure!)."""
    print("=" * 70)
    print("Example 2: Using API Key Balancer (Same API!)")
    print("=" * 70)
    print()

    # Check if API keys are available
    api_keys = [
        os.getenv("OPENAI_API_KEY_1"),
        os.getenv("OPENAI_API_KEY_2"),
        os.getenv("OPENAI_API_KEY_3"),
    ]
    api_keys = [key for key in api_keys if key]  # Filter out None values

    if not api_keys:
        print("⚠️  No API keys configured - using mock keys for demo")
        print()
        # Use mock keys for demonstration
        from unittest.mock import MagicMock, patch

        class MockClient:
            def __init__(self, api_key):
                self.api_key = api_key

            @property
            def chat(self):
                class ChatCompletions:
                    @staticmethod
                    def create(**kwargs):
                        response = MagicMock()
                        response.choices = [
                            MagicMock(
                                message=MagicMock(content="Hello from balancer!"),
                                finish_reason="stop"
                            )
                        ]
                        response.usage = MagicMock(
                            prompt_tokens=15,
                            completion_tokens=5,
                            total_tokens=20
                        )
                        return response

                from types import SimpleNamespace
                return SimpleNamespace(completions=ChatCompletions())

            @property
            def completions(self):
                from types import SimpleNamespace
                return SimpleNamespace(create=lambda **k: None)

            @property
            def embeddings(self):
                from types import SimpleNamespace
                return SimpleNamespace(create=lambda **k: None)

            @property
            def images(self):
                from types import SimpleNamespace
                return SimpleNamespace(generate=lambda **k: None)

            @property
            def audio(self):
                from types import SimpleNamespace
                return SimpleNamespace(
                    transcriptions=SimpleNamespace(create=lambda **k: None),
                    translations=SimpleNamespace(create=lambda **k: None)
                )

        api_keys = ["sk-mock-key-1", "sk-mock-key-2", "sk-mock-key-3"]
        patch_openai = patch("api_key_balancer.balancer.OpenAI", side_effect=MockClient)
        patch_openai.start()

    from api_key_balancer import OpenAIAPIBalancer

    # Initialize balancer (drop-in replacement!)
    client = OpenAIAPIBalancer(
        api_keys=api_keys,
        enable_auto_exclusion=True,  # Bonus: auto-exclude failing keys
        failure_rate_threshold=0.75
    )

    # Make a request - EXACT SAME API AS OPENAI!
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": "You are a helpful assistant."},
            {"role": "user", "content": "Say hello in 5 words or less."}
        ],
        temperature=0.7,
        max_tokens=50
    )

    print(f"Response: {response.choices[0].message.content}")
    print(f"Tokens used: {response.usage.total_tokens}")
    print()

    # Bonus: Get statistics from balancer
    stats = client.get_statistics()
    print("Balancer Statistics:")
    print(f"  Total requests: {stats['total_requests']}")
    print(f"  Workers: {len(stats['workers'])}")
    print(f"  Keys in use: {len(api_keys)}")
    print()

    # Cleanup
    client.shutdown(wait=False)


def show_migration_steps():
    """Show step-by-step migration guide."""
    print("=" * 70)
    print("Migration Guide: From OpenAI to API Key Balancer")
    print("=" * 70)
    print()

    print("Step 1: Change your import")
    print("  Before: from openai import OpenAI")
    print("  After:  from api_key_balancer import OpenAIAPIBalancer")
    print()

    print("Step 2: Change initialization")
    print("  Before: client = OpenAI(api_key='sk-...')")
    print("  After:  client = OpenAIAPIBalancer(api_keys=['sk-1', 'sk-2', 'sk-3'])")
    print()

    print("Step 3: Keep everything else the same!")
    print("  response = client.chat.completions.create(...)")
    print("  # No changes needed!")
    print()

    print("Benefits you get:")
    print("  ✓ Load balancing across multiple API keys")
    print("  ✓ Automatic retry on failures")
    print("  ✓ Auto-exclusion of failing keys")
    print("  ✓ Real-time monitoring dashboard")
    print("  ✓ Token usage tracking")
    print()


def main():
    """Run all examples."""
    show_migration_steps()

    # Run OpenAI example
    try:
        example_with_openai()
    except Exception as e:
        print(f"OpenAI example error: {e}\n")

    # Run balancer example
    try:
        example_with_balancer()
    except Exception as e:
        print(f"Balancer example error: {e}\n")
        import traceback
        traceback.print_exc()

    print("=" * 70)
    print("Migration examples complete!")
    print("=" * 70)


if __name__ == "__main__":
    main()
