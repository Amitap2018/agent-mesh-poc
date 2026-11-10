import checkout_service_5.fx  # noqa: F401
import checkout_service_5.invoice  # noqa: F401
import checkout_service_5.loyalty  # noqa: F401
import checkout_service_5.tax  # noqa: F401


def test_modules_import():
    assert checkout_service_5.fx is not None
