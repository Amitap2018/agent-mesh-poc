import ledger_engine.notify  # noqa: F401
import ledger_engine.pricing  # noqa: F401
import ledger_engine.kpi  # noqa: F401
import ledger_engine.loyalty  # noqa: F401


def test_modules_import():
    assert ledger_engine.notify is not None
