import crm_api_3.auth  # noqa: F401
import crm_api_3.scheduling  # noqa: F401


def test_modules_import():
    assert crm_api_3.auth is not None
