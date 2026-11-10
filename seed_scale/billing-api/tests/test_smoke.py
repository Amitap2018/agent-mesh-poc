import billing_api.textclean  # noqa: F401
import billing_api.auth  # noqa: F401
import billing_api.kpi  # noqa: F401
import billing_api.notify  # noqa: F401


def test_modules_import():
    assert billing_api.textclean is not None
