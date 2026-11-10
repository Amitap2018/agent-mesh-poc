import support_core.textclean  # noqa: F401
import support_core.invoice  # noqa: F401
import support_core.notify  # noqa: F401


def test_modules_import():
    assert support_core.textclean is not None
