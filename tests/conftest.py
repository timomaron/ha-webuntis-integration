"""Einstellungen für alle Tests."""
import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Erlaubt Home Assistant in den Tests, unsere eigene Integration zu laden."""
    yield
