import warehouse_api.inventory  # noqa: F401
import warehouse_api.pricing  # noqa: F401
import warehouse_api.auth  # noqa: F401


def test_modules_import():
    assert warehouse_api.inventory is not None
