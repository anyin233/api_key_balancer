from importlib import import_module


def test_package_exports_balancer():
    module = import_module("api_key_balancer")

    assert hasattr(module, "OpenAIAPIBalancer"), "OpenAIAPIBalancer should be exposed at package root"
    assert hasattr(module, "APIRequest"), "APIRequest should be exposed at package root"
    assert hasattr(module, "RequestStatus"), "RequestStatus should be exposed at package root"
