import checkout_core.loyalty  # noqa: F401
import checkout_core.ratelimit  # noqa: F401
import checkout_core.invoice  # noqa: F401
import checkout_core.scheduling  # noqa: F401


def test_modules_import():
    assert checkout_core.loyalty is not None
