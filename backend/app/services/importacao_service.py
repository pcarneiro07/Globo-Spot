# backend/app/services/importacao_service.py

from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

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
    ImportUploadSummary,
)
from app.services.io_service import (
    dataframe_preview_records,
    read_csv_robust_from_bytes,
    write_json_log,
)
from app.services.masters_service import (
    read_master_spot,
    read_master_totais,
    write_master_spot,
    write_master_totais,
)
from app.services.parsing_service import (
    ensure_dt,
    infer_praca_from_text,
    norm_cols,
    parse_date_series_robust,
    parse_datetime_series_robust,
    parse_ptbr_date_series,
)


# ============================================================
# PARSERS DE UPLOAD
# ============================================================

def parse_upload_tvs_unicas_min_a_min(df: pd.DataFrame) -> pd.DataFrame:
    df = norm_cols(df)

    if "dt" in df.columns:
        dt = parse_datetime_series_robust(df["dt"])

    elif "dt_original_format" in df.columns:
        dt = parse_datetime_series_robust(df["dt_original_format"])

    elif "dt_audiencia_kantar_date" in df.columns:
        sdata = df["dt_audiencia_kantar_date"]
        dtx = parse_ptbr_date_series(sdata)

        if dtx.notna().mean() < 0.6:
            dtx = parse_datetime_series_robust(sdata)

        dt = dtx

    else:
        df = ensure_dt(df, "upload_tvs_unicas")
        dt = df["dt"]

    emiss_col = None
    for c in ["emissora_bool", "emissora", "praca", "praça"]:
        if c in df.columns:
            emiss_col = c
            break

    if emiss_col is None:
        raise KeyError("Não achei coluna de emissora. Exemplo esperado: emissora_bool / emissora.")

    praca = df[emiss_col].apply(infer_praca_from_text)

    metric_col = None
    for c in [
        TVS_UNICAS_METRIC_COL,
        "qt_unique_devices",
        "unique_devices",
        "devices_unicos",
        "devices únicos",
        "devices unicos",
    ]:
        if c in df.columns:
            metric_col = c
            break

    if metric_col is None:
        for col in df.columns:
            c0 = str(col).lower()
            if "devices" in c0 and ("unico" in c0 or "único" in c0):
                metric_col = col
                break

    if metric_col is None:
        raise KeyError(
            "Não achei coluna de métrica. "
            "Exemplo esperado: qt_unique_devices_spot_por_emissora / Devices únicos."
        )

    metric = pd.to_numeric(df[metric_col], errors="coerce")

    out = pd.DataFrame(
        {
            "dt": dt,
            "praça_identificada": praca,
            TVS_UNICAS_METRIC_COL: metric,
        }
    ).dropna(subset=["dt", "praça_identificada", TVS_UNICAS_METRIC_COL])

    out = out[out["praça_identificada"].isin(PRACAS_FIXAS)].copy()
    out["dt"] = pd.to_datetime(out["dt"], errors="coerce").dt.floor("min")

    return out[TVS_UNICAS_OUTPUT_COLUMNS].copy()


def parse_upload_tvs_totais(df: pd.DataFrame) -> pd.DataFrame:
    raw = df.copy()
    raw.columns = [str(c).strip() for c in raw.columns]
    low = {c.lower().strip(): c for c in raw.columns}

    c_data = low.get("data") or low.get("dt") or low.get("date")
    c_praca = low.get("praça") or low.get("praca") or low.get("emissora")
    c_val = low.get("valor") or low.get("value") or low.get("tvs_totais") or low.get("tv_total")

    if "dt_audiencia_kantar_date" in low:
        c_data = low["dt_audiencia_kantar_date"]

    if c_val is None:
        for key in low.keys():
            if "devices" in key and ("unico" in key or "único" in key):
                c_val = low[key]
                break

    if c_data is None:
        raise KeyError(f"Não achei coluna de data no upload. Colunas: {list(raw.columns)}")

    sdata = raw[c_data]
    dt = parse_ptbr_date_series(sdata)

    if dt.notna().mean() < 0.6:
        dt = parse_date_series_robust(sdata)

    data = dt.dt.date

    if c_praca is None:
        raise KeyError("Não achei coluna de praça/emissora no upload. Exemplo esperado: emissora / praça.")

    prc = raw[c_praca].apply(infer_praca_from_text)

    if c_val is None:
        num_candidates = []

        for c in raw.columns:
            if c == c_data or c == c_praca:
                continue

            s = pd.to_numeric(raw[c], errors="coerce")

            if s.notna().mean() > 0.8:
                num_candidates.append((c, s.notna().mean()))

        if num_candidates:
            num_candidates = sorted(num_candidates, key=lambda x: -x[1])
            c_val = num_candidates[0][0]

    if c_val is None:
        raise KeyError("Não achei coluna de valor. Exemplo esperado: Valor.")

    val = pd.to_numeric(raw[c_val], errors="coerce")

    out = pd.DataFrame(
        {
            "Data": data,
            "Praça": prc,
            "Valor": val,
        }
    ).dropna(subset=["Data", "Praça", "Valor"])

    out = out[out["Praça"].isin(PRACAS_FIXAS)].copy()

    return out[TVS_TOTAIS_OUTPUT_COLUMNS].copy()


def parse_upload_bytes(kind: ImportKind, files: List[bytes]) -> pd.DataFrame:
    dfs = []

    for data in files:
        dfs.append(read_csv_robust_from_bytes(data))

    if not dfs:
        raise ValueError("Nenhum arquivo enviado.")

    df_concat = pd.concat(dfs, ignore_index=True)

    if kind == ImportKind.spot:
        return parse_upload_tvs_unicas_min_a_min(df_concat)

    if kind == ImportKind.totais:
        return parse_upload_tvs_totais(df_concat)

    raise ValueError(f"Tipo de importação inválido: {kind}")


# ============================================================
# PREVIEW
# ============================================================

def build_import_preview(kind: ImportKind, df_new: pd.DataFrame) -> ImportPreviewResponse:
    if kind == ImportKind.spot:
        first_available = pd.to_datetime(df_new["dt"], errors="coerce").min()
        last_available = pd.to_datetime(df_new["dt"], errors="coerce").max()
        pracas = sorted(df_new["praça_identificada"].dropna().unique().tolist())

    else:
        first_available = pd.to_datetime(df_new["Data"], errors="coerce").min()
        last_available = pd.to_datetime(df_new["Data"], errors="coerce").max()
        pracas = sorted(df_new["Praça"].dropna().unique().tolist())

    return ImportPreviewResponse(
        success=True,
        message="Preview gerado.",
        summary=ImportUploadSummary(
            kind=kind,
            total_rows=int(len(df_new)),
            standardized_rows=int(len(df_new)),
            pracas_detectadas=pracas,
            first_available=first_available,
            last_available=last_available,
        ),
        preview=dataframe_preview_records(df_new, limit=30),
    )


# ============================================================
# DUPLICADOS
# ============================================================

def detect_dup_spot(df_new: pd.DataFrame):
    df_new = df_new.copy()
    df_new["dt"] = pd.to_datetime(df_new["dt"], errors="coerce").dt.floor("min")
    df_new = df_new.dropna(subset=["dt", "praça_identificada"])

    dup_total = 0
    dup_by_praca: Dict[str, int] = {}
    dup_dt_list_by_praca: Dict[str, list] = {}
    samples = []

    for praca in sorted(df_new["praça_identificada"].unique()):
        new_p = df_new[df_new["praça_identificada"] == praca].copy()
        master = read_master_spot(praca)

        if master.empty:
            dup_by_praca[praca] = 0
            dup_dt_list_by_praca[praca] = []
            continue

        master_keys = set(master["dt"].tolist())
        new_keys = new_p["dt"].tolist()

        dts_dup = sorted([dtv for dtv in new_keys if dtv in master_keys])
        cdup = len(dts_dup)

        dup_by_praca[praca] = cdup
        dup_dt_list_by_praca[praca] = dts_dup
        dup_total += cdup

        if cdup > 0:
            pick = dts_dup[:30]
            old_map = master.set_index("dt")[TVS_UNICAS_METRIC_COL]
            new_map = new_p.set_index("dt")[TVS_UNICAS_METRIC_COL]

            for dtv in pick:
                samples.append(
                    {
                        "praca": praca,
                        "key": pd.Timestamp(dtv).strftime("%d/%m/%Y %H:%M"),
                        "old": old_map.get(dtv, np.nan),
                        "new": new_map.get(dtv, np.nan),
                    }
                )

    return dup_total, dup_by_praca, dup_dt_list_by_praca, pd.DataFrame(samples)


def detect_dup_totais(df_new: pd.DataFrame):
    dup_total = 0
    dup_by_praca: Dict[str, int] = {}
    dup_dt_list_by_praca: Dict[str, list] = {}
    samples = []

    for praca in sorted(df_new["Praça"].unique()):
        new_p = df_new[df_new["Praça"] == praca].copy()
        master = read_master_totais(praca)

        if master.empty:
            dup_by_praca[praca] = 0
            dup_dt_list_by_praca[praca] = []
            continue

        master_keys = set(pd.to_datetime(master["Data"], errors="coerce").dt.date.tolist())
        new_keys = pd.to_datetime(new_p["Data"], errors="coerce").dt.date.tolist()

        dts_dup = sorted([d for d in new_keys if d in master_keys])
        cdup = len(dts_dup)

        dup_by_praca[praca] = cdup
        dup_dt_list_by_praca[praca] = dts_dup
        dup_total += cdup

        if cdup > 0:
            pick = dts_dup[:60]

            old_map = master.copy()
            old_map["Data"] = pd.to_datetime(old_map["Data"], errors="coerce").dt.date
            old_map = old_map.set_index("Data")["Valor"]

            new_map = new_p.copy()
            new_map["Data"] = pd.to_datetime(new_map["Data"], errors="coerce").dt.date
            new_map = new_map.set_index("Data")["Valor"]

            for d in pick:
                samples.append(
                    {
                        "praca": praca,
                        "key": pd.Timestamp(d).strftime("%d/%m/%Y"),
                        "old": old_map.get(d, np.nan),
                        "new": new_map.get(d, np.nan),
                    }
                )

    return dup_total, dup_by_praca, dup_dt_list_by_praca, pd.DataFrame(samples)


def build_duplicate_response(kind: ImportKind, df_new: pd.DataFrame) -> DuplicateCheckResponse:
    if kind == ImportKind.spot:
        dup_total, dup_by_praca, dup_keys, sample = detect_dup_spot(df_new)

        duplicate_keys_by_praca = {
            pr: [pd.Timestamp(x).strftime("%d/%m/%Y %H:%M") for x in values[:500]]
            for pr, values in dup_keys.items()
        }

    else:
        dup_total, dup_by_praca, dup_keys, sample = detect_dup_totais(df_new)

        duplicate_keys_by_praca = {
            pr: [pd.Timestamp(x).strftime("%d/%m/%Y") for x in values[:500]]
            for pr, values in dup_keys.items()
        }

    sample_rows = []

    if sample is not None and not sample.empty:
        for _, row in sample.iterrows():
            old = row.get("old")
            new = row.get("new")

            sample_rows.append(
                DuplicateSampleRow(
                    praca=row.get("praca"),
                    key=str(row.get("key")),
                    old=None if pd.isna(old) else float(old),
                    new=None if pd.isna(new) else float(new),
                )
            )

    total_rows = int(len(df_new))
    dup_rows = int(dup_total)
    new_rows = total_rows - dup_rows

    return DuplicateCheckResponse(
        success=True,
        message="Checagem de duplicados concluída.",
        kind=kind,
        total_rows=total_rows,
        duplicated_rows=dup_rows,
        new_rows=new_rows,
        duplicated_by_praca={pr: int(dup_by_praca.get(pr, 0)) for pr in PRACAS_FIXAS},
        duplicate_keys_by_praca={pr: duplicate_keys_by_praca.get(pr, []) for pr in PRACAS_FIXAS},
        sample=sample_rows,
    )


# ============================================================
# COMMIT
# ============================================================

def apply_impute_spot_replace(df_new: pd.DataFrame) -> list[tuple[str, int, int, int]]:
    df_new = df_new.copy()
    df_new["dt"] = pd.to_datetime(df_new["dt"], errors="coerce").dt.floor("min")
    df_new = df_new.dropna(subset=["dt", "praça_identificada", TVS_UNICAS_METRIC_COL])

    results = []

    for praca in PRACAS_FIXAS:
        new_p = df_new[df_new["praça_identificada"] == praca].copy()
        master = read_master_spot(praca)

        if master.empty and new_p.empty:
            results.append((praca, 0, 0, 0))
            continue

        base = pd.concat([master, new_p], ignore_index=True)
        base["dt"] = pd.to_datetime(base["dt"], errors="coerce").dt.floor("min")
        base[TVS_UNICAS_METRIC_COL] = pd.to_numeric(base[TVS_UNICAS_METRIC_COL], errors="coerce")
        base = base.dropna(subset=["dt", TVS_UNICAS_METRIC_COL])

        before = len(base)
        base = base.sort_values("dt").drop_duplicates(subset=["dt"], keep="last")
        after = len(base)

        base["praça_identificada"] = praca
        write_master_spot(praca, base[TVS_UNICAS_OUTPUT_COLUMNS])

        results.append((praca, len(new_p), before, after))

    return results


def apply_impute_totais_replace(df_new: pd.DataFrame) -> list[tuple[str, int, int, int]]:
    results = []

    for praca in PRACAS_FIXAS:
        new_p = df_new[df_new["Praça"] == praca].copy()
        master = read_master_totais(praca)

        if master.empty and new_p.empty:
            results.append((praca, 0, 0, 0))
            continue

        base = pd.concat([master, new_p], ignore_index=True)
        base["Data"] = pd.to_datetime(base["Data"], errors="coerce").dt.date
        base["Valor"] = pd.to_numeric(base["Valor"], errors="coerce")
        base = base.dropna(subset=["Data", "Valor"])

        before = len(base)
        base = base.sort_values("Data").drop_duplicates(subset=["Data"], keep="last")
        after = len(base)

        base["Praça"] = praca
        write_master_totais(praca, base[TVS_TOTAIS_OUTPUT_COLUMNS])

        results.append((praca, len(new_p), before, after))

    return results


def commit_import_dataframe(
    kind: ImportKind,
    df_new: pd.DataFrame,
    allow_replace: bool = False,
) -> ImportCommitResponse:
    duplicate_response = build_duplicate_response(kind, df_new)

    if duplicate_response.duplicated_rows > 0 and not allow_replace:
        return ImportCommitResponse(
            success=False,
            message="Há duplicados. Para substituir, envie allow_replace=True.",
            kind=kind,
            replaced_duplicates=False,
            results=[],
        )

    if kind == ImportKind.spot:
        raw_results = apply_impute_spot_replace(df_new)
    else:
        raw_results = apply_impute_totais_replace(df_new)

    results = [
        ImportCommitResultByPraca(
            praca=praca,
            linhas_upload_na_praca=int(n_upload),
            linhas_concat_before_dedup=int(before),
            linhas_final_written=int(after),
        )
        for praca, n_upload, before, after in raw_results
    ]

    _write_import_log(
        kind=kind,
        df_new=df_new,
        duplicate_response=duplicate_response,
        allow_replace=allow_replace,
        results=results,
    )

    return ImportCommitResponse(
        success=True,
        message="Imputação concluída. Mestres atualizados.",
        kind=kind,
        replaced_duplicates=duplicate_response.duplicated_rows > 0,
        results=results,
    )


def _write_import_log(
    kind: ImportKind,
    df_new: pd.DataFrame,
    duplicate_response: DuplicateCheckResponse,
    allow_replace: bool,
    results: list[ImportCommitResultByPraca],
) -> None:
    settings = get_settings()

    if not settings.ENABLE_IMPORT_LOG:
        return

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = settings.import_logs_dir / f"import_{kind.value}_{ts}.json"

    if kind == ImportKind.spot:
        first_available = pd.to_datetime(df_new["dt"], errors="coerce").min()
        last_available = pd.to_datetime(df_new["dt"], errors="coerce").max()
        pracas = sorted(df_new["praça_identificada"].dropna().unique().tolist())
    else:
        first_available = pd.to_datetime(df_new["Data"], errors="coerce").min()
        last_available = pd.to_datetime(df_new["Data"], errors="coerce").max()
        pracas = sorted(df_new["Praça"].dropna().unique().tolist())

    data = {
        "timestamp": datetime.now().isoformat(),
        "kind": kind.value,
        "rows": int(len(df_new)),
        "pracas": pracas,
        "first_available": first_available,
        "last_available": last_available,
        "duplicated_rows": duplicate_response.duplicated_rows,
        "new_rows": duplicate_response.new_rows,
        "allow_replace": allow_replace,
        "results": [r.model_dump() for r in results],
    }

    write_json_log(data, path)
