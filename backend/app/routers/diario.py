# backend/app/routers/diario.py

from fastapi import APIRouter, HTTPException

from app.core.schemas import DiarioRequest, DiarioResponse
from app.services.diario_service import get_diario

router = APIRouter(prefix="/diario", tags=["Diário"])


@router.post("", response_model=DiarioResponse)
def diario(request: DiarioRequest):
    """
    Calcula a visão Diário:

    - tabela completa de programas;
    - gráficos automáticos dos produtos candidatos presentes na grade de referência;
    - janela de 15 minutos antes e depois de cada programa;
    - em Sul de Minas, não inclui Globo Esporte.
    """
    try:
        return get_diario(request)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Erro ao calcular Diário: {exc}",
        )
