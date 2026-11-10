import reporting_service.loyalty  # noqa: F401
import reporting_service.inventory  # noqa: F401


def test_modules_import():
    assert reporting_service.loyalty is not None
