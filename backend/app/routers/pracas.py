# backend/app/routers/pracas.py

from fastapi import APIRouter

from app.core.constants import PRACAS_FIXAS
from app.core.schemas import PracasResponse

router = APIRouter(prefix="/pracas", tags=["Praças"])


@router.get("", response_model=PracasResponse)
def listar_pracas():
    return PracasResponse(
        success=True,
        message="Praças carregadas.",
        pracas=PRACAS_FIXAS,
    )
