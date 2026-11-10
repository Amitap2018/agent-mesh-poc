import crm_service.inventory  # noqa: F401
import crm_service.scheduling  # noqa: F401
import crm_service.kpi  # noqa: F401


def test_modules_import():
    assert crm_service.inventory is not None
