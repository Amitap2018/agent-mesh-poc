import crm_core.loyalty  # noqa: F401
import crm_core.textclean  # noqa: F401
import crm_core.pricing  # noqa: F401
import crm_core.notify  # noqa: F401


def test_modules_import():
    assert crm_core.loyalty is not None
