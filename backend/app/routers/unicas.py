# backend/app/routers/unicas.py

from fastapi import APIRouter, HTTPException

from app.core.schemas import (
    UnicasComparisonRequest,
    UnicasComparisonResponse,
)
from app.services.unicas_service import get_unicas_comparison

router = APIRouter(prefix="/unicas", tags=["TVs Únicas"])


@router.post("/comparacao", response_model=UnicasComparisonResponse)
def unicas_comparacao(request: UnicasComparisonRequest):
    """
    Comparação de TVs Únicas para uma praça.

    Usa os filtros globais:
    - período referência;
    - período comparativo;
    - dias da semana;
    - faixa horária.
    """
    try:
        return get_unicas_comparison(request)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Erro ao calcular comparação de TVs Únicas: {exc}",
        )
