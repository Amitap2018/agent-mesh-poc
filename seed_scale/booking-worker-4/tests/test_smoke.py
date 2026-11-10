import booking_worker_4.textclean  # noqa: F401
import booking_worker_4.ratelimit  # noqa: F401
import booking_worker_4.notify  # noqa: F401


def test_modules_import():
    assert booking_worker_4.textclean is not None
