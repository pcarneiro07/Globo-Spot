# backend/app/services/importacao_service.py

from __future__ import annotations

import hashlib
import shutil
import unicodedata
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from app.core.config import get_settings
from app.core.constants import (
    PRACAS_FIXAS,
    TVS_TOTAIS_OUTPUT_COLUMNS,
    TVS_UNICAS_METRIC_COL,
    TVS_UNICAS_OUTPUT_COLUMNS,
)
from app.core.schemas import (
    DuplicateCheckResponse,
    DuplicateSampleRow,
    ImportCommitResponse,
    ImportCommitResultByPraca,
    ImportKind,
    ImportPreviewResponse,
    ImportRejectedRow,
    ImportUploadSummary,
)
from app.repositories.csv_repository import clear_csv_repository_cache
from app.services.io_service import (
    atomic_restore_file,
    dataframe_to_json_records,
    json_safe_value,
    read_csv_robust_from_bytes,
    write_json_log,
)
from app.services.masters_service import (
    get_spot_master_path,
    get_totais_master_path,
    read_master_spot,
    read_master_totais,
    write_master_spot,
    write_master_totais,
)
from app.services.parsing_service import (
    parse_date_series_robust,
    parse_datetime_series_robust,
    parse_ptbr_date_series,
)


SOURCE_FILE_COL = "_source_file"
SOURCE_ROW_COL = "_source_row"
INGEST_ORDER_COL = "_ingest_order"


@dataclass(frozen=True)
class ImportSourceFile:
    filename: str
    content: bytes
    sha256: str = ""

    def resolved_hash(self) -> str:
        return self.sha256 or hashlib.sha256(self.content).hexdigest()


@dataclass
class ImportNormalizationResult:
    kind: ImportKind
    dataframe: pd.DataFrame
    total_rows: int
    rejected_rows: list[dict] = field(default_factory=list)
    source_files: list[str] = field(default_factory=list)
    file_hashes: dict[str, str] = field(default_factory=dict)

    @property
    def rejection_reasons(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for row in self.rejected_rows:
            for reason in str(row.get("reason", "")).split("; "):
                if reason:
                    counts[reason] = counts.get(reason, 0) + 1
        return counts


@dataclass
class ImportCommitContext:
    operation_id: Optional[str] = None
    source_files: list[str] = field(default_factory=list)
    file_hashes: dict[str, str] = field(default_factory=dict)
    rejected_rows: int = 0
    rejection_reasons: dict[str, int] = field(default_factory=dict)
    rejected_details: list[dict] = field(default_factory=list)
    first_available: Optional[str] = None
    last_available: Optional[str] = None


def _normalize_identifier(value: object) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\ufeff", "").strip().lower()
    text = "".join(
        char
        for char in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(char)
    )
    return "_".join(text.replace("-", " ").split())


def _column_lookup(df: pd.DataFrame) -> dict[str, str]:
    return {_normalize_identifier(column): column for column in df.columns}


def _pick_column(lookup: dict[str, str], aliases: list[str]) -> Optional[str]:
    for alias in aliases:
        column = lookup.get(_normalize_identifier(alias))
        if column is not None:
            return column
    return None


def normalize_import_praca(value: object) -> Optional[str]:
    normalized = _normalize_identifier(value).replace("_", " ")
    normalized = " ".join(normalized.split())

    aliases = (
        ("Eptv Campinas", ("campinas", "eptv campinas")),
        ("Eptv Ribeirao", ("ribeirao", "eptv ribeirao")),
        ("Eptv Central", ("central", "eptv central")),
        ("Eptv Sul De Minas", ("sul de minas", "eptv sul de minas")),
    )

    for praca, accepted in aliases:
        for alias in accepted:
            if normalized == alias or normalized.startswith(alias + " "):
                return praca
    return None


def _raw_value(value: object):
    safe = json_safe_value(value)
    if isinstance(safe, (str, int, float)) or safe is None:
        return safe
    return str(safe)


def _rejected_rows(
    raw: pd.DataFrame,
    source_file: str,
    reasons_by_index: dict[object, list[str]],
) -> list[dict]:
    rejected: list[dict] = []
    for index, reasons in reasons_by_index.items():
        if not reasons:
            continue
        row = raw.loc[index]
        rejected.append(
            {
                "source_file": source_file,
                "row_number": int(raw.index.get_loc(index)) + 2,
                "reason": "; ".join(dict.fromkeys(reasons)),
                "data": {str(key): _raw_value(value) for key, value in row.items()},
            }
        )
    return rejected


def _normalize_spot_file(
    raw: pd.DataFrame,
    source_file: str,
    order_offset: int,
) -> tuple[pd.DataFrame, list[dict]]:
    lookup = _column_lookup(raw)
    dt_col = _pick_column(
        lookup,
        ["dt_original_format", "dt", "dt_audiencia_kantar_date", "data_hora"],
    )
    praca_col = _pick_column(lookup, ["emissora_bool", "emissora", "praca", "praça"])
    metric_col = _pick_column(
        lookup,
        [
            TVS_UNICAS_METRIC_COL,
            "qt_unique_devices",
            "unique_devices",
            "devices_unicos",
            "devices únicos",
            "tvs_unicas",
        ],
    )

    missing = []
    if dt_col is None:
        missing.append("dt_original_format")
    if praca_col is None:
        missing.append("emissora_bool")
    if metric_col is None:
        missing.append(TVS_UNICAS_METRIC_COL)
    if missing:
        raise ValueError(
            f"CSV de TVs Únicas inválido ({source_file}). Colunas ausentes: {missing}."
        )

    dt = parse_datetime_series_robust(raw[dt_col]).dt.floor("min")
    praca = raw[praca_col].apply(normalize_import_praca)
    metric_text = raw[metric_col].astype(str).str.strip().str.replace(",", ".", regex=False)
    metric = pd.to_numeric(metric_text, errors="coerce")

    reasons: dict[object, list[str]] = {index: [] for index in raw.index}
    for index in raw.index[dt.isna()]:
        reasons[index].append("data/hora inválida")
    for index in raw.index[praca.isna()]:
        reasons[index].append(f"praça desconhecida: {_raw_value(raw.at[index, praca_col])}")
    for index in raw.index[metric.isna()]:
        reasons[index].append("valor não numérico")
    for index in raw.index[metric.notna() & (metric < 0)]:
        reasons[index].append("valor negativo")

    finite = metric.notna() & np.isfinite(metric)
    non_integer = finite & ~np.isclose(metric, np.round(metric))
    for index in raw.index[non_integer]:
        reasons[index].append("valor deve ser inteiro")

    valid_mask = pd.Series(
        [not reasons[index] for index in raw.index],
        index=raw.index,
        dtype=bool,
    )
    valid = pd.DataFrame(
        {
            "dt": dt.loc[valid_mask].tolist(),
            "praça_identificada": praca.loc[valid_mask].tolist(),
            TVS_UNICAS_METRIC_COL: np.round(metric.loc[valid_mask]).astype("int64").tolist(),
            SOURCE_FILE_COL: source_file,
            SOURCE_ROW_COL: [int(raw.index.get_loc(index)) + 2 for index in raw.index[valid_mask]],
            INGEST_ORDER_COL: [order_offset + int(raw.index.get_loc(index)) for index in raw.index[valid_mask]],
        }
    )
    return valid.reset_index(drop=True), _rejected_rows(raw, source_file, reasons)


def _normalize_totais_file(
    raw: pd.DataFrame,
    source_file: str,
    order_offset: int,
) -> tuple[pd.DataFrame, list[dict]]:
    lookup = _column_lookup(raw)
    date_col = _pick_column(lookup, ["data", "dt", "date", "dt_audiencia_kantar_date"])
    praca_col = _pick_column(lookup, ["praça", "praca", "emissora"])
    value_col = _pick_column(lookup, ["valor", "value", "tvs_totais", "tv_total", "devices_unicos"])

    missing = []
    if date_col is None:
        missing.append("Data")
    if praca_col is None:
        missing.append("Praça")
    if value_col is None:
        missing.append("Valor")
    if missing:
        raise ValueError(f"CSV de TVs Totais inválido ({source_file}). Colunas ausentes: {missing}.")

    date_value = parse_ptbr_date_series(raw[date_col])
    unresolved = date_value.isna()
    if unresolved.any():
        date_value.loc[unresolved] = parse_date_series_robust(raw.loc[unresolved, date_col])
    date_value = date_value.dt.date
    praca = raw[praca_col].apply(normalize_import_praca)
    value_text = raw[value_col].astype(str).str.strip().str.replace(",", ".", regex=False)
    value = pd.to_numeric(value_text, errors="coerce")

    reasons: dict[object, list[str]] = {index: [] for index in raw.index}
    for index in raw.index[pd.isna(date_value)]:
        reasons[index].append("data inválida")
    for index in raw.index[praca.isna()]:
        reasons[index].append(f"praça desconhecida: {_raw_value(raw.at[index, praca_col])}")
    for index in raw.index[value.isna()]:
        reasons[index].append("valor não numérico")
    for index in raw.index[value.notna() & (value < 0)]:
        reasons[index].append("valor negativo")

    valid_mask = pd.Series(
        [not reasons[index] for index in raw.index],
        index=raw.index,
        dtype=bool,
    )
    valid = pd.DataFrame(
        {
            "Data": date_value.loc[valid_mask].tolist(),
            "Praça": praca.loc[valid_mask].tolist(),
            "Valor": value.loc[valid_mask].astype(float).tolist(),
            SOURCE_FILE_COL: source_file,
            SOURCE_ROW_COL: [int(raw.index.get_loc(index)) + 2 for index in raw.index[valid_mask]],
            INGEST_ORDER_COL: [order_offset + int(raw.index.get_loc(index)) for index in raw.index[valid_mask]],
        }
    )
    return valid.reset_index(drop=True), _rejected_rows(raw, source_file, reasons)


def parse_upload_tvs_unicas_min_a_min(df: pd.DataFrame) -> pd.DataFrame:
    """Compatibilidade: normaliza um DataFrame e devolve apenas linhas válidas."""
    valid, _ = _normalize_spot_file(df, "upload.csv", 0)
    return valid[TVS_UNICAS_OUTPUT_COLUMNS].copy()


def parse_upload_tvs_totais(df: pd.DataFrame) -> pd.DataFrame:
    """Compatibilidade: normaliza um DataFrame e devolve apenas linhas válidas."""
    valid, _ = _normalize_totais_file(df, "upload.csv", 0)
    return valid[TVS_TOTAIS_OUTPUT_COLUMNS].copy()


def parse_upload_bytes(
    kind: ImportKind,
    files: List[ImportSourceFile | bytes],
) -> ImportNormalizationResult:
    if not files:
        raise ValueError("Nenhum arquivo enviado.")

    normalized_files: list[ImportSourceFile] = []
    for index, item in enumerate(files):
        if isinstance(item, bytes):
            normalized_files.append(ImportSourceFile(f"upload_{index + 1}.csv", item))
        else:
            normalized_files.append(item)

    frames: list[pd.DataFrame] = []
    rejected: list[dict] = []
    total_rows = 0
    order_offset = 0

    for source in normalized_files:
        raw = read_csv_robust_from_bytes(source.content)
        total_rows += len(raw)
        if kind == ImportKind.spot:
            valid, invalid = _normalize_spot_file(raw, source.filename, order_offset)
        elif kind == ImportKind.totais:
            valid, invalid = _normalize_totais_file(raw, source.filename, order_offset)
        else:
            raise ValueError(f"Tipo de importação inválido: {kind}")
        frames.append(valid)
        rejected.extend(invalid)
        order_offset += len(raw)

    output_columns = TVS_UNICAS_OUTPUT_COLUMNS if kind == ImportKind.spot else TVS_TOTAIS_OUTPUT_COLUMNS
    metadata_columns = [SOURCE_FILE_COL, SOURCE_ROW_COL, INGEST_ORDER_COL]
    dataframe = (
        pd.concat(frames, ignore_index=True)
        if frames
        else pd.DataFrame(columns=output_columns + metadata_columns)
    )
    return ImportNormalizationResult(
        kind=kind,
        dataframe=dataframe,
        total_rows=total_rows,
        rejected_rows=rejected,
        source_files=[source.filename for source in normalized_files],
        file_hashes={source.filename: source.resolved_hash() for source in normalized_files},
    )


def _availability(kind: ImportKind, df: pd.DataFrame):
    if df.empty:
        return None, None, []
    if kind == ImportKind.spot:
        dates = pd.to_datetime(df["dt"], errors="coerce")
        pracas = sorted(df["praça_identificada"].dropna().unique().tolist())
    else:
        dates = pd.to_datetime(df["Data"], errors="coerce")
        pracas = sorted(df["Praça"].dropna().unique().tolist())
    return dates.min(), dates.max(), pracas


def build_import_preview(
    kind: ImportKind,
    normalized: ImportNormalizationResult | pd.DataFrame,
) -> ImportPreviewResponse:
    if isinstance(normalized, pd.DataFrame):
        normalized = ImportNormalizationResult(kind, normalized, len(normalized))
    df_new = normalized.dataframe
    first_available, last_available, pracas = _availability(kind, df_new)
    visible_columns = TVS_UNICAS_OUTPUT_COLUMNS if kind == ImportKind.spot else TVS_TOTAIS_OUTPUT_COLUMNS
    return ImportPreviewResponse(
        success=True,
        message="Preview gerado.",
        summary=ImportUploadSummary(
            kind=kind,
            total_rows=int(normalized.total_rows),
            standardized_rows=int(len(df_new)),
            valid_rows=int(len(df_new)),
            rejected_rows=int(len(normalized.rejected_rows)),
            rejection_reasons=normalized.rejection_reasons,
            source_files=normalized.source_files,
            pracas_detectadas=pracas,
            first_available=first_available,
            last_available=last_available,
        ),
        preview=dataframe_to_json_records(df_new[visible_columns].head(30)),
        rejected_preview=[ImportRejectedRow(**row) for row in normalized.rejected_rows[:100]],
    )


def _key_columns(kind: ImportKind) -> list[str]:
    return ["praça_identificada", "dt"] if kind == ImportKind.spot else ["Praça", "Data"]


def _praca_column(kind: ImportKind) -> str:
    return "praça_identificada" if kind == ImportKind.spot else "Praça"


def _date_column(kind: ImportKind) -> str:
    return "dt" if kind == ImportKind.spot else "Data"


def _value_column(kind: ImportKind) -> str:
    return TVS_UNICAS_METRIC_COL if kind == ImportKind.spot else "Valor"


def _normalize_pending_dataframe(kind: ImportKind, df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    if INGEST_ORDER_COL not in out.columns:
        out[INGEST_ORDER_COL] = range(len(out))
    if SOURCE_FILE_COL not in out.columns:
        out[SOURCE_FILE_COL] = "upload.csv"
    if SOURCE_ROW_COL not in out.columns:
        out[SOURCE_ROW_COL] = range(2, len(out) + 2)

    if kind == ImportKind.spot:
        out["dt"] = pd.to_datetime(out["dt"], errors="coerce").dt.floor("min")
        out[TVS_UNICAS_METRIC_COL] = pd.to_numeric(out[TVS_UNICAS_METRIC_COL], errors="coerce")
        out = out.dropna(subset=["dt", "praça_identificada", TVS_UNICAS_METRIC_COL])
    else:
        out["Data"] = pd.to_datetime(out["Data"], errors="coerce").dt.date
        out["Valor"] = pd.to_numeric(out["Valor"], errors="coerce")
        out = out.dropna(subset=["Data", "Praça", "Valor"])
    return out.sort_values(INGEST_ORDER_COL).reset_index(drop=True)


def _master_for(kind: ImportKind, praca: str) -> pd.DataFrame:
    return read_master_spot(praca) if kind == ImportKind.spot else read_master_totais(praca)


def _format_key(kind: ImportKind, value: object) -> str:
    timestamp = pd.Timestamp(value)
    return timestamp.strftime("%d/%m/%Y %H:%M" if kind == ImportKind.spot else "%d/%m/%Y")


def build_duplicate_response(kind: ImportKind, df_new: pd.DataFrame) -> DuplicateCheckResponse:
    df = _normalize_pending_dataframe(kind, df_new)
    keys = _key_columns(kind)
    praca_col = _praca_column(kind)
    date_col = _date_column(kind)
    value_col = _value_column(kind)

    internal_excess_mask = df.duplicated(subset=keys, keep="last")
    internal_excess = int(internal_excess_mask.sum())
    internal_keys = df.loc[df.duplicated(subset=keys, keep=False), keys].drop_duplicates()
    deduped = df.drop_duplicates(subset=keys, keep="last").copy()

    duplicated_by_praca: Dict[str, int] = {praca: 0 for praca in PRACAS_FIXAS}
    duplicate_keys_by_praca: Dict[str, list[str]] = {praca: [] for praca in PRACAS_FIXAS}
    samples: list[DuplicateSampleRow] = []

    for _, key_row in internal_keys.iterrows():
        praca = str(key_row[praca_col])
        value = key_row[date_col]
        group = df[(df[praca_col] == praca) & (df[date_col] == value)].sort_values(INGEST_ORDER_COL)
        duplicated_by_praca[praca] += max(0, len(group) - 1)
        key_text = _format_key(kind, value)
        duplicate_keys_by_praca[praca].append(key_text)
        if len(samples) < 60:
            samples.append(
                DuplicateSampleRow(
                    praca=praca,
                    key=key_text,
                    old=float(group.iloc[0][value_col]),
                    new=float(group.iloc[-1][value_col]),
                    conflict_type="internal",
                    source_file=str(group.iloc[-1][SOURCE_FILE_COL]),
                    row_number=int(group.iloc[-1][SOURCE_ROW_COL]),
                )
            )

    master_conflicts = 0
    master_conflict_keys: set[tuple[str, object]] = set()
    for praca in sorted(deduped[praca_col].dropna().unique().tolist()):
        upload_praca = deduped[deduped[praca_col] == praca].copy()
        master = _master_for(kind, praca)
        if master.empty:
            continue
        if kind == ImportKind.spot:
            master[date_col] = pd.to_datetime(master[date_col], errors="coerce").dt.floor("min")
        else:
            master[date_col] = pd.to_datetime(master[date_col], errors="coerce").dt.date
        master = master.dropna(subset=[date_col]).drop_duplicates(subset=[date_col], keep="last")
        old_values = master.set_index(date_col)[value_col]

        for _, upload_row in upload_praca.iterrows():
            key_value = upload_row[date_col]
            if key_value not in old_values.index:
                continue
            master_conflicts += 1
            master_conflict_keys.add((praca, key_value))
            duplicated_by_praca[praca] += 1
            key_text = _format_key(kind, key_value)
            duplicate_keys_by_praca[praca].append(key_text)
            if len(samples) < 60:
                samples.append(
                    DuplicateSampleRow(
                        praca=praca,
                        key=key_text,
                        old=float(old_values.loc[key_value]),
                        new=float(upload_row[value_col]),
                        conflict_type="master",
                        source_file=str(upload_row[SOURCE_FILE_COL]),
                        row_number=int(upload_row[SOURCE_ROW_COL]),
                    )
                )

    internal_key_set = {
        (str(row[praca_col]), row[date_col]) for _, row in internal_keys.iterrows()
    }
    conflicting_keys = len(internal_key_set | master_conflict_keys)
    for praca in PRACAS_FIXAS:
        duplicate_keys_by_praca[praca] = list(dict.fromkeys(duplicate_keys_by_praca[praca]))[:500]

    duplicated_rows = internal_excess + master_conflicts
    return DuplicateCheckResponse(
        success=True,
        message="Checagem de duplicados concluída.",
        kind=kind,
        total_rows=int(len(df)),
        duplicated_rows=duplicated_rows,
        new_rows=int(len(deduped) - master_conflicts),
        internal_duplicated_rows=internal_excess,
        master_duplicated_rows=master_conflicts,
        conflicting_keys=conflicting_keys,
        duplicated_by_praca=duplicated_by_praca,
        duplicate_keys_by_praca=duplicate_keys_by_praca,
        sample=samples,
    )


def detect_dup_spot(df_new: pd.DataFrame):
    response = build_duplicate_response(ImportKind.spot, df_new)
    return (
        response.duplicated_rows,
        response.duplicated_by_praca,
        response.duplicate_keys_by_praca,
        pd.DataFrame([item.model_dump() for item in response.sample]),
    )


def detect_dup_totais(df_new: pd.DataFrame):
    response = build_duplicate_response(ImportKind.totais, df_new)
    return (
        response.duplicated_rows,
        response.duplicated_by_praca,
        response.duplicate_keys_by_praca,
        pd.DataFrame([item.model_dump() for item in response.sample]),
    )


def _target_path(kind: ImportKind, praca: str) -> Path:
    return get_spot_master_path(praca) if kind == ImportKind.spot else get_totais_master_path(praca)


def _prepare_frames(
    kind: ImportKind,
    df_new: pd.DataFrame,
) -> tuple[dict[str, pd.DataFrame], list[ImportCommitResultByPraca]]:
    df = _normalize_pending_dataframe(kind, df_new)
    keys = _key_columns(kind)
    praca_col = _praca_column(kind)
    date_col = _date_column(kind)
    value_col = _value_column(kind)
    visible_columns = TVS_UNICAS_OUTPUT_COLUMNS if kind == ImportKind.spot else TVS_TOTAIS_OUTPUT_COLUMNS
    upload = df.drop_duplicates(subset=keys, keep="last").copy()

    prepared: dict[str, pd.DataFrame] = {}
    results: list[ImportCommitResultByPraca] = []
    for praca in sorted(upload[praca_col].dropna().unique().tolist()):
        new_praca = upload[upload[praca_col] == praca].copy()
        master = _master_for(kind, praca)
        if kind == ImportKind.spot:
            master[date_col] = pd.to_datetime(master[date_col], errors="coerce").dt.floor("min")
        else:
            master[date_col] = pd.to_datetime(master[date_col], errors="coerce").dt.date
        master_keys = set(master[date_col].dropna().tolist())
        new_keys = set(new_praca[date_col].dropna().tolist())
        replaced = len(master_keys & new_keys)
        inserted = len(new_keys - master_keys)

        combined = pd.concat([master, new_praca[visible_columns]], ignore_index=True)
        combined[value_col] = pd.to_numeric(combined[value_col], errors="coerce")
        combined = combined.dropna(subset=[date_col, value_col])
        before = len(combined)
        # O mestre vem primeiro e o upload depois. Remover duplicados antes de
        # ordenar preserva essa precedencia de forma deterministica. Ordenar
        # primeiro poderia reordenar chaves iguais e fazer o valor antigo vencer.
        combined = combined.drop_duplicates(subset=[date_col], keep="last").sort_values(
            date_col,
            kind="mergesort",
        )
        if combined.duplicated(subset=[date_col]).any():
            raise RuntimeError(f"Validação de unicidade falhou para {praca}.")
        if (combined[value_col] < 0).any():
            raise RuntimeError(f"Validação de valor negativo falhou para {praca}.")
        combined[praca_col] = praca
        prepared[praca] = combined[visible_columns].copy()
        results.append(
            ImportCommitResultByPraca(
                praca=praca,
                linhas_upload_na_praca=int(len(new_praca)),
                linhas_concat_before_dedup=int(before),
                linhas_final_written=int(len(combined)),
                linhas_inseridas=int(inserted),
                linhas_substituidas=int(replaced),
            )
        )
    return prepared, results


def _verify_written_master(kind: ImportKind, praca: str) -> None:
    master = _master_for(kind, praca)
    date_col = _date_column(kind)
    value_col = _value_column(kind)
    if master.duplicated(subset=[date_col]).any():
        raise RuntimeError(f"Mestre gravado contém chaves duplicadas para {praca}.")
    values = pd.to_numeric(master[value_col], errors="coerce")
    if values.isna().any() or (values < 0).any():
        raise RuntimeError(f"Mestre gravado contém valores inválidos para {praca}.")


def _write_import_log(
    *,
    kind: ImportKind,
    operation_id: str,
    status: str,
    context: ImportCommitContext,
    duplicate_response: DuplicateCheckResponse,
    allow_replace: bool,
    results: list[ImportCommitResultByPraca],
    rolled_back: bool = False,
    error: Optional[str] = None,
) -> None:
    settings = get_settings()
    if not settings.ENABLE_IMPORT_LOG:
        return
    timestamp = datetime.now(timezone.utc)
    path = settings.import_logs_dir / (
        f"import_{kind.value}_{timestamp.strftime('%Y%m%d_%H%M%S')}_{operation_id}.json"
    )
    write_json_log(
        {
            "operation_id": operation_id,
            "timestamp": timestamp.isoformat(),
            "status": status,
            "kind": kind.value,
            "source_files": context.source_files,
            "file_hashes": context.file_hashes,
            "pracas": [result.praca for result in results],
            "first_available": context.first_available,
            "last_available": context.last_available,
            "inserted_rows": sum(result.linhas_inseridas for result in results),
            "replaced_rows": sum(result.linhas_substituidas for result in results),
            "rejected_rows": context.rejected_rows,
            "rejection_reasons": context.rejection_reasons,
            "rejected_details": context.rejected_details,
            "internal_duplicated_rows": duplicate_response.internal_duplicated_rows,
            "master_duplicated_rows": duplicate_response.master_duplicated_rows,
            "allow_replace": allow_replace,
            "rolled_back": rolled_back,
            "error": error,
            "results": [result.model_dump() for result in results],
        },
        path,
    )


def commit_import_dataframe(
    kind: ImportKind,
    df_new: pd.DataFrame,
    allow_replace: bool = False,
    context: Optional[ImportCommitContext] = None,
) -> ImportCommitResponse:
    context = context or ImportCommitContext()
    operation_id = context.operation_id or uuid.uuid4().hex[:12]
    duplicate_response = build_duplicate_response(kind, df_new)

    if duplicate_response.duplicated_rows > 0 and not allow_replace:
        response = ImportCommitResponse(
            success=False,
            message="Há conflitos. Para substituir, confirme com allow_replace=True.",
            kind=kind,
            replaced_duplicates=False,
            results=[],
            operation_id=operation_id,
            rejected_rows=context.rejected_rows,
        )
        _write_import_log(
            kind=kind,
            operation_id=operation_id,
            status="blocked_conflicts",
            context=context,
            duplicate_response=duplicate_response,
            allow_replace=allow_replace,
            results=[],
        )
        return response

    if df_new is None or df_new.empty:
        response = ImportCommitResponse(
            success=False,
            message="Nenhuma linha válida disponível para commit.",
            kind=kind,
            replaced_duplicates=False,
            results=[],
            operation_id=operation_id,
            rejected_rows=context.rejected_rows,
        )
        _write_import_log(
            kind=kind,
            operation_id=operation_id,
            status="blocked_no_valid_rows",
            context=context,
            duplicate_response=duplicate_response,
            allow_replace=allow_replace,
            results=[],
        )
        return response

    prepared, results = _prepare_frames(kind, df_new)
    settings = get_settings()
    transaction_root = settings.resolved_data_dir / ".runtime_transactions"
    transaction_dir = transaction_root / operation_id
    transaction_dir.mkdir(parents=True, exist_ok=False)
    durable_backup_dir = settings.backups_dir / f"import_{operation_id}"
    if settings.ENABLE_BACKUP_BEFORE_WRITE:
        durable_backup_dir.mkdir(parents=True, exist_ok=False)

    snapshots: dict[str, tuple[Path, Optional[Path], bool]] = {}
    try:
        for praca in prepared:
            target = _target_path(kind, praca)
            existed = target.exists()
            snapshot = transaction_dir / target.name if existed else None
            if existed and snapshot is not None:
                shutil.copy2(target, snapshot)
                if settings.ENABLE_BACKUP_BEFORE_WRITE:
                    shutil.copy2(target, durable_backup_dir / target.name)
            snapshots[praca] = (target, snapshot, existed)

        for praca, frame in prepared.items():
            if kind == ImportKind.spot:
                write_master_spot(praca, frame, create_backup=False)
            else:
                write_master_totais(praca, frame, create_backup=False)

        for praca in prepared:
            _verify_written_master(kind, praca)

    except Exception as error:
        rollback_errors: list[str] = []
        for praca, (target, snapshot, existed) in snapshots.items():
            try:
                if existed and snapshot is not None:
                    atomic_restore_file(snapshot, target)
                elif target.exists():
                    target.unlink()
            except Exception as rollback_error:
                rollback_errors.append(f"{praca}: {rollback_error}")
        clear_csv_repository_cache(kind.value)
        error_message = str(error)
        if rollback_errors:
            error_message += "; falhas no rollback: " + " | ".join(rollback_errors)
        _write_import_log(
            kind=kind,
            operation_id=operation_id,
            status="failed_rolled_back" if not rollback_errors else "failed_rollback_incomplete",
            context=context,
            duplicate_response=duplicate_response,
            allow_replace=allow_replace,
            results=results,
            rolled_back=not rollback_errors,
            error=error_message,
        )
        rollback_message = (
            f"Falha no commit. Alterações revertidas: {error_message}"
            if not rollback_errors
            else f"Falha no commit e rollback incompleto: {error_message}"
        )
        return ImportCommitResponse(
            success=False,
            message=rollback_message,
            kind=kind,
            replaced_duplicates=False,
            results=[],
            operation_id=operation_id,
            rejected_rows=context.rejected_rows,
            rolled_back=not rollback_errors,
        )
    finally:
        shutil.rmtree(transaction_dir, ignore_errors=True)

    clear_csv_repository_cache(kind.value)
    inserted_rows = sum(result.linhas_inseridas for result in results)
    replaced_rows = sum(result.linhas_substituidas for result in results)
    _write_import_log(
        kind=kind,
        operation_id=operation_id,
        status="success",
        context=context,
        duplicate_response=duplicate_response,
        allow_replace=allow_replace,
        results=results,
    )
    return ImportCommitResponse(
        success=True,
        message="Importação concluída. Mestres atualizados.",
        kind=kind,
        replaced_duplicates=replaced_rows > 0 or duplicate_response.internal_duplicated_rows > 0,
        results=results,
        operation_id=operation_id,
        inserted_rows=inserted_rows,
        replaced_rows=replaced_rows,
        rejected_rows=context.rejected_rows,
        rolled_back=False,
    )


def apply_impute_spot_replace(df_new: pd.DataFrame) -> list[tuple[str, int, int, int]]:
    prepared, results = _prepare_frames(ImportKind.spot, df_new)
    for praca, frame in prepared.items():
        write_master_spot(praca, frame)
    clear_csv_repository_cache("spot")
    return [
        (
            result.praca,
            result.linhas_upload_na_praca,
            result.linhas_concat_before_dedup,
            result.linhas_final_written,
        )
        for result in results
    ]


def apply_impute_totais_replace(df_new: pd.DataFrame) -> list[tuple[str, int, int, int]]:
    prepared, results = _prepare_frames(ImportKind.totais, df_new)
    for praca, frame in prepared.items():
        write_master_totais(praca, frame)
    clear_csv_repository_cache("totais")
    return [
        (
            result.praca,
            result.linhas_upload_na_praca,
            result.linhas_concat_before_dedup,
            result.linhas_final_written,
        )
        for result in results
    ]
