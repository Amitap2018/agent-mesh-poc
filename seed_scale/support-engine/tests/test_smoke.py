import support_engine.shipping  # noqa: F401
import support_engine.textclean  # noqa: F401
import support_engine.scheduling  # noqa: F401


def test_modules_import():
    assert support_engine.shipping is not None
