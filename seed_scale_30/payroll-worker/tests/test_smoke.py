import payroll_worker.kpi  # noqa: F401
import payroll_worker.textclean  # noqa: F401


def test_modules_import():
    assert payroll_worker.kpi is not None
