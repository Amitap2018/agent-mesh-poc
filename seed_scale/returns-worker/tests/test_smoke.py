import returns_worker.loyalty  # noqa: F401
import returns_worker.shipping  # noqa: F401


def test_modules_import():
    assert returns_worker.loyalty is not None
