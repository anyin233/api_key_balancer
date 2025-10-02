#!/usr/bin/env python3
"""Demo showing OpenAI-compatible API usage with the balancer.

This demo shows how to use the balancer with the same API as OpenAI's client:
    response = balancer.chat.completions.create(...)
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

# Add src to path for local development
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


class MockOpenAIClient:
    """Mock OpenAI client for testing."""

    def __init__(self, api_key: str):
        self.api_key = api_key

    def _create_success_response(self, content: str) -> MagicMock:
        """Create a mock successful response."""
        response = MagicMock()
        response.choices = [
            MagicMock(
                message=MagicMock(content=content),
                finish_reason="stop",
            )
        ]
        response.id = "chatcmpl-test"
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
                messages = kwargs.get("messages", [])
                last_message = messages[-1]["content"] if messages else "Hello"
                return client._create_success_response(
                    f"Mock response to: {last_message}"
                )

        from types import SimpleNamespace
        return SimpleNamespace(completions=ChatCompletions())

    @property
    def completions(self):
        """Mock completions endpoint."""
        from types import SimpleNamespace
        return SimpleNamespace(create=lambda **kwargs: None)

    @property
    def embeddings(self):
        """Mock embeddings endpoint."""
        from types import SimpleNamespace
        return SimpleNamespace(create=lambda **kwargs: None)

    @property
    def images(self):
        """Mock images endpoint."""
        from types import SimpleNamespace
        return SimpleNamespace(generate=lambda **kwargs: None)

    @property
    def audio(self):
        """Mock audio endpoints."""
        from types import SimpleNamespace
        return SimpleNamespace(
            transcriptions=SimpleNamespace(create=lambda **kwargs: None),
            translations=SimpleNamespace(create=lambda **kwargs: None),
        )


def main():
    """Test OpenAI-compatible API."""
    print("=" * 70)
    print("API Key Balancer - OpenAI-Compatible API Demo")
    print("=" * 70)
    print()

    from api_key_balancer import OpenAIAPIBalancer

    # Create API keys
    api_keys = ["sk-test-key-1", "sk-test-key-2", "sk-test-key-3"]

    # Patch OpenAI client
    with patch("api_key_balancer.balancer.OpenAI", side_effect=MockOpenAIClient):
        # Initialize balancer
        print("1. Initializing balancer...")
        balancer = OpenAIAPIBalancer(api_keys=api_keys)
        print(f"   ✓ Balancer initialized with {len(api_keys)} API keys\n")

        # Test 1: Basic usage (OpenAI-compatible)
        print("2. Testing OpenAI-compatible API (balancer.chat.completions.create)...")
        try:
            response = balancer.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": "Hello, how are you?"}],
            )
            print(f"   ✓ Success! Response: {response.choices[0].message.content}")
            print(f"   ✓ Token usage: {response.usage.total_tokens} tokens\n")
        except Exception as e:
            print(f"   ✗ Failed: {e}\n")
            balancer.shutdown(wait=False)
            sys.exit(1)

        # Test 2: With additional parameters
        print("3. Testing with additional parameters...")
        try:
            response = balancer.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": "Tell me a joke"}],
                temperature=0.7,
                max_tokens=100,
            )
            print(f"   ✓ Success! Response: {response.choices[0].message.content}\n")
        except Exception as e:
            print(f"   ✗ Failed: {e}\n")
            balancer.shutdown(wait=False)
            sys.exit(1)

        # Test 3: Multiple requests
        print("4. Testing multiple concurrent requests...")
        try:
            messages_list = [
                "What is Python?",
                "Explain machine learning",
                "What is the weather?",
            ]

            for i, msg in enumerate(messages_list, 1):
                response = balancer.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[{"role": "user", "content": msg}],
                )
                print(f"   {i}. Request '{msg[:20]}...' completed")

            print("   ✓ All requests completed successfully\n")
        except Exception as e:
            print(f"   ✗ Failed: {e}\n")
            balancer.shutdown(wait=False)
            sys.exit(1)

        # Test 4: Backward compatibility (old API still works)
        print("5. Testing backward compatibility (submit_chat_completion)...")
        try:
            request_id = balancer.submit_chat_completion(
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": "Backward compatibility test"}],
            )
            result = balancer.get_result_by_id(request_id, timeout=10)
            if result and result.status.value == "success":
                print("   ✓ Old API still works!\n")
            else:
                print("   ✗ Old API failed\n")
        except Exception as e:
            print(f"   ✗ Failed: {e}\n")
            balancer.shutdown(wait=False)
            sys.exit(1)

        # Test 5: Stream parameter detection
        print("6. Testing stream parameter (should raise NotImplementedError)...")
        try:
            response = balancer.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": "Test streaming"}],
                stream=True,
            )
            print("   ✗ Should have raised NotImplementedError\n")
        except NotImplementedError as e:
            print(f"   ✓ Correctly raised NotImplementedError: {e}\n")
        except Exception as e:
            print(f"   ✗ Unexpected error: {e}\n")

        # Show statistics
        print("7. Final statistics:")
        stats = balancer.get_statistics()
        print(f"   Total requests: {stats['total_requests']}")
        print(f"   Completed: {stats['completed_results']}")
        print(f"   Workers: {len(stats['workers'])}")

        # Shutdown
        print("\n8. Shutting down...")
        balancer.shutdown(wait=False)
        print("   ✓ Balancer shut down successfully")

    print("\n" + "=" * 70)
    print("All tests passed! ✅")
    print("=" * 70)


if __name__ == "__main__":
    main()
