import partner_worker.pricing  # noqa: F401
import partner_worker.auth  # noqa: F401
import partner_worker.loyalty  # noqa: F401


def test_modules_import():
    assert partner_worker.pricing is not None
