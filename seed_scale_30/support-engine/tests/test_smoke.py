import support_engine.kpi  # noqa: F401
import support_engine.loyalty  # noqa: F401


def test_modules_import():
    assert support_engine.kpi is not None
