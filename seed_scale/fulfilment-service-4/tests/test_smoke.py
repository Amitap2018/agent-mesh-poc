import fulfilment_service_4.ratelimit  # noqa: F401
import fulfilment_service_4.notify  # noqa: F401
import fulfilment_service_4.kpi  # noqa: F401


def test_modules_import():
    assert fulfilment_service_4.ratelimit is not None
