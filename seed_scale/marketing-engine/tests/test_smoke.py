import marketing_engine.kpi  # noqa: F401
import marketing_engine.notify  # noqa: F401
import marketing_engine.fx  # noqa: F401


def test_modules_import():
    assert marketing_engine.kpi is not None
