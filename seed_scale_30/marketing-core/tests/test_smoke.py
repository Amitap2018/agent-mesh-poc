import marketing_core.notify  # noqa: F401
import marketing_core.tax  # noqa: F401


def test_modules_import():
    assert marketing_core.notify is not None
