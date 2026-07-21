# backend/app/routers/faixas_horarias.py

from fastapi import APIRouter, HTTPException

from app.core.schemas import FaixasHorariasRequest, FaixasHorariasResponse
from app.services.faixas_horarias_service import get_faixas_horarias_evolucao

router = APIRouter(prefix="/faixas-horarias", tags=["Faixas Horarias"])


@router.post("/evolucao", response_model=FaixasHorariasResponse)
def faixas_horarias_evolucao(request: FaixasHorariasRequest):
    try:
        return get_faixas_horarias_evolucao(request)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Erro ao calcular evolucao por faixa horaria: {exc}",
        )
