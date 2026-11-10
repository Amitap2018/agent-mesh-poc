import checkout_api.shipping  # noqa: F401
import checkout_api.kpi  # noqa: F401
import checkout_api.ratelimit  # noqa: F401
import checkout_api.fx  # noqa: F401


def test_modules_import():
    assert checkout_api.shipping is not None
