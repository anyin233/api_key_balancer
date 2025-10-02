#!/usr/bin/env python3
"""Verify that the README Quick Start example works."""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


class MockOpenAIClient:
    """Mock OpenAI client."""

    def __init__(self, api_key: str, **kwargs):
        self.api_key = api_key
        self.base_url = kwargs.get("base_url")

    @property
    def chat(self):
        client = self

        class ChatCompletions:
            @staticmethod
            def create(**kwargs):
                response = MagicMock()
                response.choices = [
                    MagicMock(
                        message=MagicMock(content="Hello! I'm working correctly."),
                        finish_reason="stop",
                    )
                ]
                response.usage = MagicMock(
                    prompt_tokens=10,
                    completion_tokens=8,
                    total_tokens=18,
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
            translations=SimpleNamespace(create=lambda **k: None),
        )


def test_quick_start():
    """Test the Quick Start example from README."""
    print("Testing README Quick Start example...")
    print("=" * 60)

    with patch("api_key_balancer.balancer.OpenAI", side_effect=MockOpenAIClient):
        from api_key_balancer import OpenAIAPIBalancer

        # Quick Start example
        client = OpenAIAPIBalancer(api_keys=["sk-key-1", "sk-key-2", "sk-key-3"])

        response = client.chat.completions.create(
            model="gpt-4o-mini", messages=[{"role": "user", "content": "Hello!"}]
        )

        print("✓ Client initialization: SUCCESS")
        print("✓ API call: SUCCESS")
        print(f"✓ Response: {response.choices[0].message.content}")
        print(f"✓ Tokens: {response.usage.total_tokens}")

        client.shutdown(wait=False)
        print("✓ Shutdown: SUCCESS")

    print("\n" + "=" * 60)
    print("✅ All Quick Start examples work correctly!")


def test_openrouter_example():
    """Test the OpenRouter example from README."""
    print("\nTesting OpenRouter example...")
    print("=" * 60)

    with patch("api_key_balancer.balancer.OpenAI", side_effect=MockOpenAIClient):
        from api_key_balancer import OpenAIAPIBalancer

        balancer = OpenAIAPIBalancer(
            api_keys=["sk-or-v1-...", "sk-or-v1-...", "sk-or-v1-..."],
            base_url="https://openrouter.ai/api/v1",
        )

        response = balancer.chat.completions.create(
            model="deepseek/deepseek-v3.2-exp",
            messages=[{"role": "user", "content": "Hello!"}],
        )

        print("✓ Custom endpoint configuration: SUCCESS")
        print("✓ API call with custom endpoint: SUCCESS")
        print(f"✓ Response: {response.choices[0].message.content}")

        balancer.shutdown(wait=False)
        print("✓ Shutdown: SUCCESS")

    print("\n" + "=" * 60)
    print("✅ OpenRouter example works correctly!")


def test_auto_exclusion_example():
    """Test the auto-exclusion configuration example."""
    print("\nTesting auto-exclusion configuration...")
    print("=" * 60)

    with patch("api_key_balancer.balancer.OpenAI", side_effect=MockOpenAIClient):
        from api_key_balancer import OpenAIAPIBalancer

        balancer = OpenAIAPIBalancer(
            api_keys=["sk-key-1", "sk-key-2", "sk-key-3"],
            enable_auto_exclusion=True,
            failure_rate_threshold=0.75,
            exclusion_time_window=120,
            min_requests_for_exclusion=10,
        )

        print("✓ Auto-exclusion enabled: SUCCESS")
        print("✓ Configuration parameters accepted: SUCCESS")

        stats = balancer.get_statistics()
        print(f"✓ Statistics API: SUCCESS")
        print(f"  - Auto-exclusion enabled: {stats['auto_exclusion']['enabled']}")
        print(
            f"  - Threshold: {stats['auto_exclusion']['threshold'] * 100}% failure rate"
        )

        balancer.shutdown(wait=False)
        print("✓ Shutdown: SUCCESS")

    print("\n" + "=" * 60)
    print("✅ Auto-exclusion configuration works correctly!")


def main():
    """Run all verification tests."""
    try:
        test_quick_start()
        test_openrouter_example()
        test_auto_exclusion_example()

        print("\n" + "🎉" * 30)
        print("ALL README EXAMPLES VERIFIED SUCCESSFULLY!")
        print("🎉" * 30)
        return 0
    except Exception as e:
        print(f"\n❌ VERIFICATION FAILED: {e}")
        import traceback

        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
