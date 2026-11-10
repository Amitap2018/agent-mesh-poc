import marketing_service.pricing  # noqa: F401
import marketing_service.notify  # noqa: F401
import marketing_service.inventory  # noqa: F401


def test_modules_import():
    assert marketing_service.pricing is not None
