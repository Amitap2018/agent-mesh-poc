import catalog_engine.kpi  # noqa: F401
import catalog_engine.scheduling  # noqa: F401


def test_modules_import():
    assert catalog_engine.kpi is not None
