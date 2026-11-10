import checkout_worker.kpi  # noqa: F401
import checkout_worker.shipping  # noqa: F401
import checkout_worker.scheduling  # noqa: F401


def test_modules_import():
    assert checkout_worker.kpi is not None
