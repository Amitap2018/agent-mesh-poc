import billing_worker_6.fx  # noqa: F401
import billing_worker_6.pricing  # noqa: F401
import billing_worker_6.kpi  # noqa: F401


def test_modules_import():
    assert billing_worker_6.fx is not None
