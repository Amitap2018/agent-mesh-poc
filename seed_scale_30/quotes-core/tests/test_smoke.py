import quotes_core.shipping  # noqa: F401
import quotes_core.inventory  # noqa: F401


def test_modules_import():
    assert quotes_core.shipping is not None
