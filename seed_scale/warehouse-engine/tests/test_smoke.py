import warehouse_engine.inventory  # noqa: F401
import warehouse_engine.pricing  # noqa: F401


def test_modules_import():
    assert warehouse_engine.inventory is not None
