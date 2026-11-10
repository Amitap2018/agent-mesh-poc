import billing_service.shipping  # noqa: F401
import billing_service.fx  # noqa: F401
import billing_service.invoice  # noqa: F401
import billing_service.scheduling  # noqa: F401


def test_modules_import():
    assert billing_service.shipping is not None
