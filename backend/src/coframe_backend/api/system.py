"""Public system metadata endpoint."""

from fastapi import APIRouter

from coframe_backend import API_VERSION, APP_VERSION, CURRENT_PHASE
from coframe_contracts import CONTRACT_VERSION

router = APIRouter(prefix="/api/v1/system", tags=["system"])


@router.get("/info")
def system_info() -> dict[str, str]:
    return {
        "project_name": "同幕 CoFrame",
        "application_version": APP_VERSION,
        "phase": CURRENT_PHASE,
        "api_version": API_VERSION,
        "contract_version": CONTRACT_VERSION,
    }
