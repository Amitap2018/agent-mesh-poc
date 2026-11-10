import billing_service.auth  # noqa: F401
import billing_service.shipping  # noqa: F401


def test_modules_import():
    assert billing_service.auth is not None
