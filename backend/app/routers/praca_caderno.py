# backend/app/routers/praca_caderno.py

from fastapi import APIRouter, HTTPException

from app.core.schemas import (
    PracaCadernoAvailabilityResponse,
    PracaCadernoComparisonRequest,
    PracaCadernoComparisonResponse,
)
from app.services.praca_caderno_service import (
    get_praca_caderno_availability,
    get_praca_caderno_comparison,
)


router = APIRouter(
    prefix="/praca-caderno",
    tags=["Comparação Praça Caderno"],
)


@router.get(
    "/disponibilidade",
    response_model=PracaCadernoAvailabilityResponse,
)
def praca_caderno_disponibilidade():
    """
    Lista os cadernos Instar disponíveis, arquivos encontrados,
    período coberto e vínculo com a praça do Spot.
    """
    try:
        return get_praca_caderno_availability()
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Erro ao consultar disponibilidade dos cadernos: {exc}",
        )


@router.post(
    "/comparacao",
    response_model=PracaCadernoComparisonResponse,
)
def praca_caderno_comparacao(request: PracaCadernoComparisonRequest):
    """
    Compara TVs Únicas Spot minuto a minuto com Rat% Instar em blocos
    de 15 minutos, usando índice base 100 com média combinada entre
    referência e comparativo.
    """
    try:
        return get_praca_caderno_comparison(request)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Erro ao calcular Comparação Praça Caderno: {exc}",
        )
