import catalog_engine.pricing  # noqa: F401
import catalog_engine.notify  # noqa: F401
import catalog_engine.ratelimit  # noqa: F401
import catalog_engine.kpi  # noqa: F401


def test_modules_import():
    assert catalog_engine.pricing is not None
