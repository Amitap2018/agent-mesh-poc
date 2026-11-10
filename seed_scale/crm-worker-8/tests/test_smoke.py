import crm_worker_8.pricing  # noqa: F401
import crm_worker_8.tax  # noqa: F401


def test_modules_import():
    assert crm_worker_8.pricing is not None
