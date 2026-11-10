import partner_engine.inventory  # noqa: F401
import partner_engine.auth  # noqa: F401
import partner_engine.textclean  # noqa: F401


def test_modules_import():
    assert partner_engine.inventory is not None
