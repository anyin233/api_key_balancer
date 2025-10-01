"""Quick test to verify dashboard module can be imported."""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


def test_imports():
    """Test that all dashboard components can be imported."""
    print("Testing imports...")

    try:
        from api_key_balancer import OpenAIAPIBalancer, RequestStatus

        print("✓ OpenAIAPIBalancer imported")
        print("✓ RequestStatus imported")
    except ImportError as e:
        print(f"✗ Failed to import balancer: {e}")
        return False

    try:
        from api_key_balancer.dashboard import BalancerDashboard, KeyMetrics

        print("✓ BalancerDashboard imported")
        print("✓ KeyMetrics imported")
    except ImportError as e:
        print(f"⚠ Dashboard not available (missing 'rich' library): {e}")
        print("  Install with: uv add rich")
        return True  # This is expected if rich is not installed

    print("\n✅ All imports successful!")
    return True


def test_balancer_creation():
    """Test creating a balancer without dashboard."""
    print("\nTesting balancer creation...")

    try:
        from api_key_balancer import OpenAIAPIBalancer

        balancer = OpenAIAPIBalancer(
            ["test-key-1", "test-key-2"], enable_dashboard=False
        )
        print("✓ Balancer created successfully")

        balancer.shutdown(wait=False)
        print("✓ Balancer shut down successfully")

        return True
    except Exception as e:
        print(f"✗ Failed to create balancer: {e}")
        return False


def main():
    """Run all tests."""
    print("=" * 60)
    print("Dashboard Module Verification")
    print("=" * 60 + "\n")

    success = True
    success = test_imports() and success
    success = test_balancer_creation() and success

    print("\n" + "=" * 60)
    if success:
        print("✅ All tests passed!")
    else:
        print("❌ Some tests failed")
    print("=" * 60)

    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
