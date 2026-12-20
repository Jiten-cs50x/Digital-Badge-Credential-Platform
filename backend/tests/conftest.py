import pytest
from django.core.cache import cache


@pytest.fixture(autouse=True)
def clear_api_throttle_cache():
    """Keep rate-limit counters isolated between tests."""
    cache.clear()
    yield
    cache.clear()
