# backend/app/routers/status.py

from fastapi import APIRouter

from app.core.schemas import DataAvailabilityResponse, MastersStatusResponse
from app.services.data_availability_service import get_data_availability_status
from app.services.masters_service import get_masters_status

router = APIRouter(prefix="/status", tags=["Status"])


@router.get("/data-availability", response_model=DataAvailabilityResponse)
def data_availability_status():
    """
    Retorna a disponibilidade das bases usadas pelo GloboSpot.

    Em modo Synapse, consulta diretamente o schema configurado em
    SYNAPSE_STD_SCHEMA e mostra, por praça:

    - TVs Únicas;
    - TVs Totais;
    - Grade;
    - primeiro e último dia disponíveis;
    - quantidade de registros e dias;
    - cobertura horária do último dia, quando aplicável;
    - defasagem em relação à praça mais atualizada do mesmo conjunto.
    """
    return get_data_availability_status()


@router.get("/masters", response_model=MastersStatusResponse)
def masters_status():
    """
    Mantém o endpoint legado de status dos CSVs mestres.

    A nova tela de visão geral deve consumir:
    GET /api/status/data-availability
    """
    return get_masters_status()
