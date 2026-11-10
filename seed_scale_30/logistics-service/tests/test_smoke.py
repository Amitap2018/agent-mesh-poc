import logistics_service.invoice  # noqa: F401
import logistics_service.fx  # noqa: F401


def test_modules_import():
    assert logistics_service.invoice is not None
