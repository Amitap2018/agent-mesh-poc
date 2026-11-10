import fulfilment_engine.shipping  # noqa: F401
import fulfilment_engine.fx  # noqa: F401
import fulfilment_engine.loyalty  # noqa: F401
import fulfilment_engine.tax  # noqa: F401


def test_modules_import():
    assert fulfilment_engine.shipping is not None
