# backend/app/routers/importacao.py

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timedelta, timezone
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
    ImportCommitContext,
    ImportNormalizationResult,
    ImportSourceFile,
    build_duplicate_response,
    build_import_preview,
    commit_import_dataframe,
    parse_upload_bytes,
)
from app.services.io_service import atomic_write_csv, write_json_log


router = APIRouter(prefix="/importacao", tags=["Importação"])
TOKEN_RE = re.compile(r"^(spot|totais)_[a-f0-9]{32}$")


def _runtime_upload_dir() -> Path:
    settings = get_settings()
    tmp_dir = settings.resolved_data_dir / ".runtime_uploads"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    return tmp_dir


def _safe_token(upload_token: str) -> str:
    token = str(upload_token).strip().lower()
    if not TOKEN_RE.fullmatch(token):
        raise HTTPException(status_code=400, detail="Token de upload inválido.")
    return token


def _token_paths(upload_token: str) -> tuple[Path, Path]:
    token = _safe_token(upload_token)
    root = _runtime_upload_dir()
    return root / f"{token}.csv", root / f"{token}.json"


def _delete_pending_upload(upload_token: str) -> None:
    data_path, metadata_path = _token_paths(upload_token)
    data_path.unlink(missing_ok=True)
    metadata_path.unlink(missing_ok=True)


def cleanup_expired_uploads() -> int:
    root = _runtime_upload_dir()
    now = datetime.now(timezone.utc)
    removed = 0
    for metadata_path in root.glob("*.json"):
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            expires_at = datetime.fromisoformat(str(metadata["expires_at"]))
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if expires_at > now:
                continue
            token = metadata_path.stem
            data_path = root / f"{token}.csv"
            data_path.unlink(missing_ok=True)
            metadata_path.unlink(missing_ok=True)
            removed += 1
        except Exception:
            age_seconds = now.timestamp() - metadata_path.stat().st_mtime
            ttl_seconds = max(1, get_settings().IMPORT_UPLOAD_TTL_MINUTES) * 60
            if age_seconds > ttl_seconds:
                (root / f"{metadata_path.stem}.csv").unlink(missing_ok=True)
                metadata_path.unlink(missing_ok=True)
                removed += 1

    ttl_seconds = max(1, get_settings().IMPORT_UPLOAD_TTL_MINUTES) * 60
    for data_path in root.glob("*.csv"):
        if not data_path.with_suffix(".json").exists():
            age_seconds = now.timestamp() - data_path.stat().st_mtime
            if age_seconds > ttl_seconds:
                data_path.unlink(missing_ok=True)
                removed += 1
    return removed


def _save_pending_upload(normalized: ImportNormalizationResult) -> tuple[str, dict]:
    cleanup_expired_uploads()
    token = f"{normalized.kind.value}_{uuid.uuid4().hex}"
    data_path, metadata_path = _token_paths(token)
    now = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=max(1, get_settings().IMPORT_UPLOAD_TTL_MINUTES))
    preview = build_import_preview(normalized.kind, normalized)
    metadata = {
        "token": token,
        "kind": normalized.kind.value,
        "created_at": now.isoformat(),
        "expires_at": expires.isoformat(),
        "total_rows": normalized.total_rows,
        "valid_rows": len(normalized.dataframe),
        "rejected_rows": len(normalized.rejected_rows),
        "rejection_reasons": normalized.rejection_reasons,
        "rejected_details": normalized.rejected_rows,
        "rejected_preview": normalized.rejected_rows[:100],
        "source_files": normalized.source_files,
        "file_hashes": normalized.file_hashes,
        "first_available": preview.summary.first_available,
        "last_available": preview.summary.last_available,
    }
    atomic_write_csv(normalized.dataframe, data_path, encoding="utf-8")
    write_json_log(metadata, metadata_path)
    return token, metadata


def _load_pending_upload(upload_token: str, kind: ImportKind) -> tuple[pd.DataFrame, dict]:
    cleanup_expired_uploads()
    data_path, metadata_path = _token_paths(upload_token)
    if not data_path.exists() or not metadata_path.exists():
        raise HTTPException(
            status_code=404,
            detail="Upload temporário não encontrado ou expirado. Reenvie o arquivo.",
        )

    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        expires_at = datetime.fromisoformat(str(metadata["expires_at"]))
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
    except Exception as error:
        raise HTTPException(status_code=400, detail=f"Metadados do upload inválidos: {error}")

    if expires_at <= datetime.now(timezone.utc):
        _delete_pending_upload(upload_token)
        raise HTTPException(status_code=410, detail="Upload temporário expirado. Reenvie o arquivo.")
    if metadata.get("kind") != kind.value:
        raise HTTPException(status_code=400, detail="O token não pertence ao tipo de importação informado.")

    df = pd.read_csv(data_path, encoding="utf-8")
    if kind == ImportKind.spot:
        required = {"dt", "praça_identificada", "qt_unique_devices_spot_por_emissora"}
        missing = required - set(df.columns)
        if missing:
            raise HTTPException(status_code=400, detail=f"Upload inválido. Colunas ausentes: {sorted(missing)}")
        df["dt"] = pd.to_datetime(df["dt"], errors="coerce").dt.floor("min")
        df["qt_unique_devices_spot_por_emissora"] = pd.to_numeric(
            df["qt_unique_devices_spot_por_emissora"], errors="coerce"
        )
    else:
        required = {"Data", "Praça", "Valor"}
        missing = required - set(df.columns)
        if missing:
            raise HTTPException(status_code=400, detail=f"Upload inválido. Colunas ausentes: {sorted(missing)}")
        df["Data"] = pd.to_datetime(df["Data"], errors="coerce").dt.date
        df["Valor"] = pd.to_numeric(df["Valor"], errors="coerce")
    return df, metadata


async def _read_upload_files(files: List[UploadFile]) -> List[ImportSourceFile]:
    if not files:
        raise HTTPException(status_code=400, detail="Nenhum arquivo enviado.")

    settings = get_settings()
    max_bytes = max(1, int(settings.MAX_UPLOAD_MB)) * 1024 * 1024
    total_bytes = 0
    payloads: list[ImportSourceFile] = []
    for file in files:
        filename = Path(file.filename or "").name
        if not filename:
            continue
        if not filename.lower().endswith(".csv"):
            raise HTTPException(status_code=400, detail=f"Arquivo inválido: {filename}. Envie apenas CSV.")
        chunks: list[bytes] = []
        while chunk := await file.read(1024 * 1024):
            total_bytes += len(chunk)
            if total_bytes > max_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=f"Upload excede o limite configurado de {settings.MAX_UPLOAD_MB} MB.",
                )
            chunks.append(chunk)
        content = b"".join(chunks)
        if not content:
            raise HTTPException(status_code=400, detail=f"Arquivo vazio: {filename}.")
        payloads.append(ImportSourceFile(filename=filename, content=content))

    if not payloads:
        raise HTTPException(status_code=400, detail="Nenhum CSV válido foi enviado.")
    return payloads


@router.post("/preview", response_model=ImportPreviewResponse)
async def importacao_preview(
    kind: ImportKind = Form(...),
    files: List[UploadFile] = File(...),
):
    try:
        payloads = await _read_upload_files(files)
        normalized = parse_upload_bytes(kind=kind, files=payloads)
        token, _ = _save_pending_upload(normalized)
        response = build_import_preview(kind, normalized)
        response.upload_token = token
        response.message = f"Preview gerado. upload_token={token}"
        return response
    except HTTPException:
        raise
    except (KeyError, ValueError) as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Erro ao gerar preview de importação: {error}")


@router.post("/check-duplicates", response_model=DuplicateCheckResponse)
def importacao_check_duplicates(
    kind: ImportKind = Form(...),
    upload_token: str = Form(...),
):
    try:
        df_new, _ = _load_pending_upload(upload_token, kind)
        return build_duplicate_response(kind, df_new)
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Erro ao checar duplicados: {error}")


@router.post("/commit", response_model=ImportCommitResponse)
def importacao_commit(
    kind: ImportKind = Form(...),
    upload_token: str = Form(...),
    allow_replace: bool = Form(False),
):
    try:
        df_new, metadata = _load_pending_upload(upload_token, kind)
        context = ImportCommitContext(
            source_files=list(metadata.get("source_files", [])),
            file_hashes=dict(metadata.get("file_hashes", {})),
            rejected_rows=int(metadata.get("rejected_rows", 0)),
            rejection_reasons=dict(metadata.get("rejection_reasons", {})),
            rejected_details=list(metadata.get("rejected_details", [])),
            first_available=metadata.get("first_available"),
            last_available=metadata.get("last_available"),
        )
        response = commit_import_dataframe(
            kind=kind,
            df_new=df_new,
            allow_replace=allow_replace,
            context=context,
        )
        if response.success:
            _delete_pending_upload(upload_token)
        return response
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Erro ao concluir importação: {error}")
