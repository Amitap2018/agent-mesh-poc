import pricing_api_7.invoice  # noqa: F401
import pricing_api_7.fx  # noqa: F401


def test_modules_import():
    assert pricing_api_7.invoice is not None
