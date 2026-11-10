import quotes_worker_5.shipping  # noqa: F401
import quotes_worker_5.kpi  # noqa: F401
import quotes_worker_5.loyalty  # noqa: F401


def test_modules_import():
    assert quotes_worker_5.shipping is not None
