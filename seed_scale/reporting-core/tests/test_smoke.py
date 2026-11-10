import reporting_core.invoice  # noqa: F401
import reporting_core.scheduling  # noqa: F401
import reporting_core.notify  # noqa: F401
import reporting_core.shipping  # noqa: F401


def test_modules_import():
    assert reporting_core.invoice is not None
