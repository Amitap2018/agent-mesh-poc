import catalog_api.inventory  # noqa: F401
import catalog_api.loyalty  # noqa: F401
import catalog_api.ratelimit  # noqa: F401


def test_modules_import():
    assert catalog_api.inventory is not None
