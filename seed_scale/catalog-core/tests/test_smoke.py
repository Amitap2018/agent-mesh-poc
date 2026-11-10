import catalog_core.loyalty  # noqa: F401
import catalog_core.tax  # noqa: F401
import catalog_core.scheduling  # noqa: F401


def test_modules_import():
    assert catalog_core.loyalty is not None
