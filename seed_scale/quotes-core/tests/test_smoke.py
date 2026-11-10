import quotes_core.pricing  # noqa: F401
import quotes_core.notify  # noqa: F401
import quotes_core.fx  # noqa: F401
import quotes_core.ratelimit  # noqa: F401


def test_modules_import():
    assert quotes_core.pricing is not None
