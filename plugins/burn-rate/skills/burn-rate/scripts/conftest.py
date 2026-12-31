# conftest.py
"""No test may reach the network: the online price check runs automatically when a
staleness sign fires, and the snapshot-age sign fires by itself as time passes."""
import urllib.request

import pytest


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise OSError("network is disabled in tests")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
