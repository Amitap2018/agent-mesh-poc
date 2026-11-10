import pricing_api.notify  # noqa: F401
import pricing_api.shipping  # noqa: F401
import pricing_api.fx  # noqa: F401
import pricing_api.auth  # noqa: F401


def test_modules_import():
    assert pricing_api.notify is not None
