import partner_engine.ratelimit  # noqa: F401
import partner_engine.kpi  # noqa: F401
import partner_engine.textclean  # noqa: F401
import partner_engine.notify  # noqa: F401


def test_modules_import():
    assert partner_engine.ratelimit is not None
