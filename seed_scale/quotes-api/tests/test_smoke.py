import quotes_api.scheduling  # noqa: F401
import quotes_api.notify  # noqa: F401
import quotes_api.shipping  # noqa: F401


def test_modules_import():
    assert quotes_api.scheduling is not None
