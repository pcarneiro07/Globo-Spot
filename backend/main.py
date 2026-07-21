# backend/main.py

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings

from app.routers.health import router as health_router
from app.routers.status import router as status_router
from app.routers.pracas import router as pracas_router
from app.routers.unicas import router as unicas_router
from app.routers.totais import router as totais_router
from app.routers.programas import router as programas_router
from app.routers.diario import router as diario_router
from app.routers.praca_caderno import router as praca_caderno_router
from app.routers.importacao import router as importacao_router
from app.routers.faixas_horarias import router as faixas_horarias_router


def create_app() -> FastAPI:
    settings = get_settings()

    # Cria apenas pastas auxiliares:
    # - data/
    # - data/grades/
    # - data/backups/
    # - data/import_logs/
    #
    # Não altera os CSVs mestres.
    settings.ensure_runtime_dirs()

    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description=settings.APP_DESCRIPTION,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    prefix = settings.API_PREFIX

    app.include_router(health_router, prefix=prefix)
    app.include_router(status_router, prefix=prefix)
    app.include_router(pracas_router, prefix=prefix)
    app.include_router(unicas_router, prefix=prefix)
    app.include_router(totais_router, prefix=prefix)
    app.include_router(programas_router, prefix=prefix)
    app.include_router(diario_router, prefix=prefix)
    app.include_router(praca_caderno_router, prefix=prefix)
    app.include_router(importacao_router, prefix=prefix)
    app.include_router(faixas_horarias_router, prefix=prefix)

    @app.get("/")
    def root():
        return {
            "app": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "status": "ok",
            "docs": "/docs",
            "api_prefix": settings.API_PREFIX,
            "data_dir": str(settings.resolved_data_dir),
        }

    return app


app = create_app()
