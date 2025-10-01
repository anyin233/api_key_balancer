"""Top-level package for api_key_balancer."""

from .balancer import APIRequest, OpenAIAPIBalancer, RequestStatus

__all__ = [
    "APIRequest",
    "OpenAIAPIBalancer",
    "RequestStatus",
    "BalancerDashboard",
]

__version__ = "0.1.0"


# Import dashboard only if rich is available
try:
    from .dashboard import BalancerDashboard
except ImportError:
    pass  # Dashboard is optional
