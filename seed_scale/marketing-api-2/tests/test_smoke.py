import marketing_api_2.invoice  # noqa: F401
import marketing_api_2.fx  # noqa: F401
import marketing_api_2.shipping  # noqa: F401
import marketing_api_2.inventory  # noqa: F401


def test_modules_import():
    assert marketing_api_2.invoice is not None
