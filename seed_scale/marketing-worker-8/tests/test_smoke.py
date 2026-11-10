import marketing_worker_8.shipping  # noqa: F401
import marketing_worker_8.tax  # noqa: F401
import marketing_worker_8.invoice  # noqa: F401
import marketing_worker_8.inventory  # noqa: F401


def test_modules_import():
    assert marketing_worker_8.shipping is not None
