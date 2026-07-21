# backend/app/routers/programas.py

from fastapi import APIRouter, HTTPException

from app.core.schemas import (
    ProgramasAnalysisResponse,
    ProgramasAvailableResponse,
    ProgramasRequest,
)
from app.services.programas_service import (
    get_programas_analysis,
    get_programas_available,
)

router = APIRouter(prefix="/programas", tags=["Análise de Programas"])


@router.post("/disponiveis", response_model=ProgramasAvailableResponse)
def programas_disponiveis(request: ProgramasRequest):
    """
    Lista os programas disponíveis na grade do período de referência.

    Essa rota deve alimentar o multiselect/search do frontend.
    """
    try:
        return get_programas_available(request)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Erro ao buscar programas disponíveis: {exc}",
        )


@router.post("/analise", response_model=ProgramasAnalysisResponse)
def programas_analise(request: ProgramasRequest):
    """
    Calcula:
    - KPI da praça;
    - curva referência x comparativo;
    - janelas dos programas selecionados;
    - cards por programa.
    """
    try:
        return get_programas_analysis(request)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Erro ao calcular análise de programas: {exc}",
        )
