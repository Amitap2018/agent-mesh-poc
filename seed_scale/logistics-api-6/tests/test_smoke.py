import logistics_api_6.pricing  # noqa: F401
import logistics_api_6.shipping  # noqa: F401
import logistics_api_6.kpi  # noqa: F401


def test_modules_import():
    assert logistics_api_6.pricing is not None
