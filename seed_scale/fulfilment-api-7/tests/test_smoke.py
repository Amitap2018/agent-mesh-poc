import fulfilment_api_7.loyalty  # noqa: F401
import fulfilment_api_7.shipping  # noqa: F401
import fulfilment_api_7.notify  # noqa: F401


def test_modules_import():
    assert fulfilment_api_7.loyalty is not None
