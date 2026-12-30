"""Offline tests must provide their own transport."""

import pytest


@pytest.fixture(autouse=True)
def offline_transport(request, monkeypatch):
    if request.node.get_closest_marker("live") is not None:
        return

    def unexpected_client(*args, **kwargs):
        pytest.fail("unexpected hotel transport access")

    monkeypatch.setattr("swoop_hotels._hotels._get_client", unexpected_client)
