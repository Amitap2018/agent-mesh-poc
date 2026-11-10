import ledger_core.inventory  # noqa: F401
import ledger_core.scheduling  # noqa: F401


def test_modules_import():
    assert ledger_core.inventory is not None
