import crm_worker.scheduling  # noqa: F401
import crm_worker.fx  # noqa: F401
import crm_worker.invoice  # noqa: F401


def test_modules_import():
    assert crm_worker.scheduling is not None
