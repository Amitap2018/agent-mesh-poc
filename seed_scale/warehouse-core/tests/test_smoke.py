import warehouse_core.invoice  # noqa: F401
import warehouse_core.scheduling  # noqa: F401
import warehouse_core.ratelimit  # noqa: F401


def test_modules_import():
    assert warehouse_core.invoice is not None
