import booking_engine.pricing  # noqa: F401
import booking_engine.scheduling  # noqa: F401


def test_modules_import():
    assert booking_engine.pricing is not None
