import fulfilment_worker.ratelimit  # noqa: F401
import fulfilment_worker.pricing  # noqa: F401
import fulfilment_worker.tax  # noqa: F401


def test_modules_import():
    assert fulfilment_worker.ratelimit is not None
