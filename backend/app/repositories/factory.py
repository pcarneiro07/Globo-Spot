# backend/app/repositories/factory.py

from functools import lru_cache

from app.core.config import get_settings
from app.repositories.csv_repository import CsvRepository
from app.repositories.synapse_repository import SynapseRepository


@lru_cache(maxsize=1)
def get_repository():
    """
    Retorna o repositório ativo conforme o .env.

    GLOBOSPOT_DATA_BACKEND=csv
        Usa CSVs/Excel locais.

    GLOBOSPOT_DATA_BACKEND=synapse
        Usa Azure Synapse via queries parametrizadas.
    """
    settings = get_settings()

    if settings.use_synapse:
        return SynapseRepository()

    return CsvRepository()


def clear_repository_cache() -> None:
    """
    Limpa cache do repositório.

    Útil se mudar .env/configuração durante desenvolvimento.
    """
    get_repository.cache_clear()
