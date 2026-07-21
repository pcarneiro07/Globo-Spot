# backend/app/routers/importacao.py

import uuid
from pathlib import Path
from typing import List

import pandas as pd
from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.core.config import get_settings
from app.core.schemas import (
    DuplicateCheckResponse,
    ImportCommitResponse,
    ImportKind,
    ImportPreviewResponse,
)
from app.services.importacao_service import (
    build_duplicate_response,
    build_import_preview,
    commit_import_dataframe,
    parse_upload_bytes,
)

router = APIRouter(prefix="/importacao", tags=["Importação"])


# ============================================================
# Helpers internos do router
# ============================================================

def _runtime_upload_dir() -> Path:
    """
    Pasta temporária para uploads padronizados.

    Não altera os CSVs mestres.
    Serve apenas para guardar o dataframe padronizado entre:
    - preview;
    - checagem de duplicados;
    - commit.
    """
    settings = get_settings()
    tmp_dir = settings.resolved_data_dir / ".runtime_uploads"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    return tmp_dir


def _token_path(upload_token: str) -> Path:
    safe = str(upload_token).strip().replace("/", "").replace("\\", "")
    return _runtime_upload_dir() / f"{safe}.csv"


def _save_pending_upload(kind: ImportKind, df: pd.DataFrame) -> str:
    token = f"{kind.value}_{uuid.uuid4().hex}"
    path = _token_path(token)
    df.to_csv(path, index=False, encoding="utf-8")
    return token


def _load_pending_upload(upload_token: str, kind: ImportKind) -> pd.DataFrame:
    path = _token_path(upload_token)

    if not path.exists():
        raise HTTPException(
            status_code=404,
            detail="Upload temporário não encontrado. Reenvie o arquivo.",
        )

    df = pd.read_csv(path, encoding="utf-8")

    if kind == ImportKind.spot:
        required = {"dt", "praça_identificada", "qt_unique_devices_spot_por_emissora"}
        missing = required - set(df.columns)

        if missing:
            raise HTTPException(
                status_code=400,
                detail=f"Upload temporário inválido para TVs Únicas. Colunas ausentes: {sorted(missing)}",
            )

        df["dt"] = pd.to_datetime(df["dt"], errors="coerce").dt.floor("min")
        df["qt_unique_devices_spot_por_emissora"] = pd.to_numeric(
            df["qt_unique_devices_spot_por_emissora"],
            errors="coerce",
        )

    else:
        required = {"Data", "Praça", "Valor"}
        missing = required - set(df.columns)

        if missing:
            raise HTTPException(
                status_code=400,
                detail=f"Upload temporário inválido para TVs Totais. Colunas ausentes: {sorted(missing)}",
            )

        df["Data"] = pd.to_datetime(df["Data"], errors="coerce").dt.date
        df["Valor"] = pd.to_numeric(df["Valor"], errors="coerce")

    return df


async def _read_upload_files(files: List[UploadFile]) -> List[bytes]:
    if not files:
        raise HTTPException(
            status_code=400,
            detail="Nenhum arquivo enviado.",
        )

    payloads: List[bytes] = []

    for file in files:
        if not file.filename:
            continue

        if not file.filename.lower().endswith(".csv"):
            raise HTTPException(
                status_code=400,
                detail=f"Arquivo inválido: {file.filename}. Envie apenas CSV.",
            )

        content = await file.read()

        if not content:
            raise HTTPException(
                status_code=400,
                detail=f"Arquivo vazio: {file.filename}.",
            )

        payloads.append(content)

    if not payloads:
        raise HTTPException(
            status_code=400,
            detail="Nenhum CSV válido foi enviado.",
        )

    return payloads


# ============================================================
# Rotas
# ============================================================

@router.post("/preview", response_model=ImportPreviewResponse)
async def importacao_preview(
    kind: ImportKind = Form(...),
    files: List[UploadFile] = File(...),
):
    """
    Recebe 1 ou mais CSVs, padroniza e retorna preview.

    Também salva um upload_token temporário dentro do campo message,
    no formato:

    upload_token=<token>

    Esse token deve ser usado nas próximas rotas:
    - /check-duplicates
    - /commit
    """
    try:
        payloads = await _read_upload_files(files)
        df_new = parse_upload_bytes(kind=kind, files=payloads)
        token = _save_pending_upload(kind, df_new)

        response = build_import_preview(kind, df_new)
        response.message = f"Preview gerado. upload_token={token}"

        return response

    except HTTPException:
        raise

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Erro ao gerar preview de importação: {exc}",
        )


@router.post("/check-duplicates", response_model=DuplicateCheckResponse)
def importacao_check_duplicates(
    kind: ImportKind = Form(...),
    upload_token: str = Form(...),
):
    """
    Checa duplicados do upload temporário contra os mestres legados.

    Não grava nada nos mestres.
    """
    try:
        df_new = _load_pending_upload(upload_token, kind)
        return build_duplicate_response(kind, df_new)

    except HTTPException:
        raise

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Erro ao checar duplicados: {exc}",
        )


@router.post("/commit", response_model=ImportCommitResponse)
def importacao_commit(
    kind: ImportKind = Form(...),
    upload_token: str = Form(...),
    allow_replace: bool = Form(False),
):
    """
    Grava o upload nos CSVs mestres legados.

    Regras:
    - Se houver duplicados e allow_replace=False, não grava.
    - Se houver duplicados e allow_replace=True, novo prevalece.
    - Os nomes/estrutura dos mestres são preservados.
    - O service de escrita faz backup e escrita atômica quando habilitado.
    """
    try:
        df_new = _load_pending_upload(upload_token, kind)
        response = commit_import_dataframe(
            kind=kind,
            df_new=df_new,
            allow_replace=allow_replace,
        )

        if response.success:
            try:
                _token_path(upload_token).unlink(missing_ok=True)
            except Exception:
                pass

        return response

    except HTTPException:
        raise

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Erro ao concluir importação: {exc}",
        )
