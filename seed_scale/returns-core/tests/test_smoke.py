import returns_core.invoice  # noqa: F401
import returns_core.textclean  # noqa: F401
import returns_core.auth  # noqa: F401


def test_modules_import():
    assert returns_core.invoice is not None
