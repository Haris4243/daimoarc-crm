"""Pytest configuration for DaimoArc tests."""
import pytest
import asyncio

# Configure asyncio mode for pytest-asyncio
pytest_plugins = ('pytest_asyncio',)


@pytest.fixture
def event_loop():
    """Create an event loop for async tests."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()