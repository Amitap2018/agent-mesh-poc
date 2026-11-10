import partner_api.ratelimit  # noqa: F401
import partner_api.scheduling  # noqa: F401
import partner_api.loyalty  # noqa: F401
import partner_api.pricing  # noqa: F401


def test_modules_import():
    assert partner_api.ratelimit is not None
