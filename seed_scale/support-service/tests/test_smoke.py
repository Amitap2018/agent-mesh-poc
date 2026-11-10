import support_service.pricing  # noqa: F401
import support_service.textclean  # noqa: F401


def test_modules_import():
    assert support_service.pricing is not None
