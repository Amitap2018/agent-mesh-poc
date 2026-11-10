import billing_core.pricing  # noqa: F401
import billing_core.inventory  # noqa: F401


def test_modules_import():
    assert billing_core.pricing is not None
