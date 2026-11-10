import fulfilment_api.scheduling  # noqa: F401
import fulfilment_api.kpi  # noqa: F401
import fulfilment_api.pricing  # noqa: F401
import fulfilment_api.auth  # noqa: F401


def test_modules_import():
    assert fulfilment_api.scheduling is not None
