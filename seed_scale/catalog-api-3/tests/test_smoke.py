import catalog_api_3.tax  # noqa: F401
import catalog_api_3.scheduling  # noqa: F401
import catalog_api_3.notify  # noqa: F401


def test_modules_import():
    assert catalog_api_3.tax is not None
