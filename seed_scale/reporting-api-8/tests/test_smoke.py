import reporting_api_8.shipping  # noqa: F401
import reporting_api_8.kpi  # noqa: F401
import reporting_api_8.notify  # noqa: F401
import reporting_api_8.ratelimit  # noqa: F401


def test_modules_import():
    assert reporting_api_8.shipping is not None
