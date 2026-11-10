import fulfilment_service_3.invoice  # noqa: F401
import fulfilment_service_3.fx  # noqa: F401
import fulfilment_service_3.ratelimit  # noqa: F401


def test_modules_import():
    assert fulfilment_service_3.invoice is not None
