import partner_service_9.auth  # noqa: F401
import partner_service_9.textclean  # noqa: F401
import partner_service_9.pricing  # noqa: F401


def test_modules_import():
    assert partner_service_9.auth is not None
