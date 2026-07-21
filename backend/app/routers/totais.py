# backend/app/routers/totais.py

from fastapi import APIRouter, HTTPException

from app.core.schemas import (
    TotaisMensalRequest,
    TotaisMensalResponse,
    TotaisSemanalRequest,
    TotaisSemanalResponse,
)
from app.services.totais_service import (
    get_totais_mensal,
    get_totais_semanal,
)

router = APIRouter(prefix="/totais", tags=["TVs Totais"])


@router.post("/mensal", response_model=TotaisMensalResponse)
def totais_mensal(request: TotaisMensalRequest):
    """
    Série mensal de TVs Totais.

    Equivalente à aba mensal atual.
    """
    try:
        return get_totais_mensal(request)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Erro ao calcular TVs Totais mensal: {exc}",
        )


@router.post("/semanal", response_model=TotaisSemanalResponse)
def totais_semanal(request: TotaisSemanalRequest):
    """
    Série semanal de TVs Totais.

    Mantém a regra legada:
    - Semana 1 = 01/01 até o primeiro domingo;
    - depois semanas completas de segunda a domingo.
    """
    try:
        return get_totais_semanal(request)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Erro ao calcular TVs Totais semanal: {exc}",
        )
