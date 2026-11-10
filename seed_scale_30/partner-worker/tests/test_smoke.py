import partner_worker.shipping  # noqa: F401
import partner_worker.textclean  # noqa: F401


def test_modules_import():
    assert partner_worker.shipping is not None
