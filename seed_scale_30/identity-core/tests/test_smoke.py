import identity_core.shipping  # noqa: F401
import identity_core.inventory  # noqa: F401
import identity_core.tax  # noqa: F401


def test_modules_import():
    assert identity_core.shipping is not None
