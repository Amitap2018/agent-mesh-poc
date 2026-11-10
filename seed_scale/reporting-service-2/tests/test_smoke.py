import reporting_service_2.notify  # noqa: F401
import reporting_service_2.loyalty  # noqa: F401


def test_modules_import():
    assert reporting_service_2.notify is not None
