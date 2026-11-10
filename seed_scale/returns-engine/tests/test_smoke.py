import returns_engine.loyalty  # noqa: F401
import returns_engine.scheduling  # noqa: F401
import returns_engine.inventory  # noqa: F401


def test_modules_import():
    assert returns_engine.loyalty is not None
