import ledger_service_3.textclean  # noqa: F401
import ledger_service_3.shipping  # noqa: F401
import ledger_service_3.tax  # noqa: F401
import ledger_service_3.fx  # noqa: F401


def test_modules_import():
    assert ledger_service_3.textclean is not None
