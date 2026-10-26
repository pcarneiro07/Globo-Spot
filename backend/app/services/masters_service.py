# backend/app/services/masters_service.py

from datetime import datetime
from pathlib import Path
from typing import Optional

import pandas as pd

from app.core.config import get_settings
from app.core.constants import (
    PRACAS_FIXAS,
    TVS_TOTAIS_OUTPUT_COLUMNS,
    TVS_UNICAS_METRIC_COL,
    TVS_UNICAS_OUTPUT_COLUMNS,
    spot_master_filename,
    totais_master_filename,
)
from app.core.schemas import MasterFileStatus, MastersStatusResponse
from app.services.io_service import (
    atomic_write_csv,
    backup_file_if_exists,
    read_csv_path_robust,
)
from app.services.parsing_service import (
    ensure_dt,
    infer_praca_from_filename,
    infer_praca_from_text,
)


def repair_swapped_ddmm_to_mmdd(dt_series: pd.Series) -> pd.Series:
    """
    Repara caso clássico em que datas DD/MM foram interpretadas como MM/DD.

    Regra conservadora:
    - aplica apenas no ano mais recente;
    - poucos registros;
    - muitos meses distintos;
    - quase todos os dias iguais a 1.
    """
    s = pd.to_datetime(dt_series, errors="coerce")

    if s.notna().sum() == 0:
        return s

    years = s.dt.year.dropna().astype(int)
    if years.empty:
        return s

    y_max = int(years.max())
    mask_y = s.dt.year == y_max

    s_y = s[mask_y].dropna()
    if s_y.empty:
        return s

    n = len(s_y)
    months_n = int(s_y.dt.month.nunique())
    days_n = int(s_y.dt.day.nunique())
    frac_day1 = float((s_y.dt.day == 1).mean())

    suspicious = (n <= 40) and (months_n >= 8) and (days_n <= 3) and (frac_day1 >= 0.80)

    if not suspicious:
        return s

    idx_fix = mask_y & s.notna() & (s.dt.day == 1) & (s.dt.month.between(1, 12))

    if idx_fix.any():
        fixed = s.copy()
        old_month = fixed.loc[idx_fix].dt.month.astype(int)

        fixed.loc[idx_fix] = pd.to_datetime(
            {
                "year": y_max,
                "month": 1,
                "day": old_month,
            },
            errors="coerce",
        )

        return fixed

    return s


def get_spot_master_path(praca: str) -> Path:
    settings = get_settings()
    return spot_master_filename(praca, settings.resolved_data_dir)


def get_totais_master_path(praca: str) -> Path:
    settings = get_settings()
    return totais_master_filename(praca, settings.resolved_data_dir)


def read_master_spot(praca: str) -> pd.DataFrame:
    """
    Lê mestre legado de TVs Únicas.
    """
    path = get_spot_master_path(praca)

    if not path.exists():
        return pd.DataFrame(columns=TVS_UNICAS_OUTPUT_COLUMNS)

    df = read_csv_path_robust(path)
    df.columns = [str(c).strip().lower() for c in df.columns]

    if "dt" not in df.columns:
        raise KeyError(f"Mestre {path.name} precisa ter coluna dt")

    df["dt"] = pd.to_datetime(df["dt"], errors="coerce").dt.floor("min")
    df[TVS_UNICAS_METRIC_COL] = pd.to_numeric(
        df.get(TVS_UNICAS_METRIC_COL),
        errors="coerce",
    )

    df = df.dropna(subset=["dt", TVS_UNICAS_METRIC_COL])
    df["praça_identificada"] = praca

    return df[TVS_UNICAS_OUTPUT_COLUMNS].copy()


def write_master_spot(
    praca: str,
    df: pd.DataFrame,
    create_backup: bool = True,
) -> None:
    """
    Grava mestre legado de TVs Únicas preservando estrutura.
    """
    settings = get_settings()
    path = get_spot_master_path(praca)

    out = df.copy()
    out["dt"] = pd.to_datetime(out["dt"], errors="coerce").dt.floor("min")
    out[TVS_UNICAS_METRIC_COL] = pd.to_numeric(out[TVS_UNICAS_METRIC_COL], errors="coerce")
    out["praça_identificada"] = praca
    out = out.dropna(subset=["dt", TVS_UNICAS_METRIC_COL])
    out = out[TVS_UNICAS_OUTPUT_COLUMNS].sort_values("dt")

    if create_backup and settings.ENABLE_BACKUP_BEFORE_WRITE:
        backup_file_if_exists(path, settings.backups_dir, suffix="spot")

    atomic_write_csv(out, path, encoding="utf-8")


def read_master_totais(praca: str) -> pd.DataFrame:
    """
    Lê mestre legado de TVs Totais.
    """
    path = get_totais_master_path(praca)

    if not path.exists():
        return pd.DataFrame(columns=TVS_TOTAIS_OUTPUT_COLUMNS)

    df = read_csv_path_robust(path).copy()

    cols_low = {str(c).lower().strip(): c for c in df.columns}

    c_data = cols_low.get("data") or cols_low.get("dt") or cols_low.get("date")
    c_praca = cols_low.get("praça") or cols_low.get("praca") or cols_low.get("emissora")
    c_val = cols_low.get("valor") or cols_low.get("tvs_totais") or cols_low.get("value")

    if c_val is None:
        for key, orig in cols_low.items():
            if "valor" in key or "total" in key or "tvs" in key:
                c_val = orig
                break

    if c_data is None or c_val is None:
        raise KeyError(
            f"Mestre `{path.name}` precisa ter colunas Data e Valor. "
            f"Colunas: {list(df.columns)}"
        )

    s_txt = df[c_data].astype(str).str.strip()

    mask_iso = s_txt.str.match(r"^\d{4}-\d{2}-\d{2}$", na=False)
    mask_br = s_txt.str.match(r"^\d{1,2}/\d{1,2}/\d{4}$", na=False)

    if float(mask_iso.mean()) >= 0.60:
        dt = pd.to_datetime(s_txt, errors="coerce", format="%Y-%m-%d")
    elif float(mask_br.mean()) >= 0.60:
        dt = pd.to_datetime(s_txt, errors="coerce", dayfirst=True)
    else:
        dt = pd.to_datetime(s_txt, errors="coerce")
        if dt.notna().mean() < 0.60:
            dt = pd.to_datetime(s_txt, errors="coerce", dayfirst=True)

    dt = repair_swapped_ddmm_to_mmdd(dt)
    data = dt.dt.date

    if c_praca is None:
        prc = pd.Series([praca] * len(df))
    else:
        prc = df[c_praca].apply(infer_praca_from_text).fillna(praca)

    val = pd.to_numeric(df[c_val], errors="coerce")

    out = pd.DataFrame(
        {
            "Data": data,
            "Praça": prc,
            "Valor": val,
        }
    ).dropna(subset=["Data", "Praça", "Valor"])

    out["Praça"] = out["Praça"].astype(str)

    return out[out["Praça"] == praca][TVS_TOTAIS_OUTPUT_COLUMNS].copy()


def write_master_totais(
    praca: str,
    df: pd.DataFrame,
    create_backup: bool = True,
) -> None:
    """
    Grava mestre legado de TVs Totais preservando estrutura.
    """
    settings = get_settings()
    path = get_totais_master_path(praca)

    out = df.copy()
    out["Data"] = pd.to_datetime(out["Data"], errors="coerce").dt.date
    out["Valor"] = pd.to_numeric(out["Valor"], errors="coerce")
    out["Praça"] = praca
    out = out.dropna(subset=["Data", "Valor"])
    out = out[TVS_TOTAIS_OUTPUT_COLUMNS].sort_values("Data")

    if create_backup and settings.ENABLE_BACKUP_BEFORE_WRITE:
        backup_file_if_exists(path, settings.backups_dir, suffix="totais")

    atomic_write_csv(out, path, encoding="utf-8")


def load_all_data_spot() -> Optional[pd.DataFrame]:
    """
    Carrega todos os mestres Spot legados disponíveis.
    """
    settings = get_settings()
    files = list(settings.resolved_data_dir.glob("Spot * Diretoria.csv"))

    if not files:
        return None

    dfs = []

    for path in files:
        praca = infer_praca_from_filename(path.name)
        if praca is None:
            continue

        try:
            df = read_csv_path_robust(path)
            df = ensure_dt(df, path.name)
            df["praça_identificada"] = praca
            df[TVS_UNICAS_METRIC_COL] = pd.to_numeric(
                df.get(TVS_UNICAS_METRIC_COL),
                errors="coerce",
            )
            df = df.dropna(subset=["dt", TVS_UNICAS_METRIC_COL])
            df["dt"] = pd.to_datetime(df["dt"], errors="coerce").dt.floor("min")
            dfs.append(df[TVS_UNICAS_OUTPUT_COLUMNS])
        except Exception:
            continue

    if not dfs:
        return None

    out = pd.concat(dfs, ignore_index=True)
    out = out[out["praça_identificada"].isin(PRACAS_FIXAS)].copy()

    return out


def load_tvs_totais_masters() -> Optional[pd.DataFrame]:
    """
    Carrega todos os mestres de TVs Totais legados.
    """
    dfs = []

    for praca in PRACAS_FIXAS:
        try:
            df = read_master_totais(praca)
            if df is None or df.empty:
                continue
            dfs.append(df)
        except Exception:
            continue

    if not dfs:
        return None

    out = pd.concat(dfs, ignore_index=True)
    out["Data"] = pd.to_datetime(out["Data"], errors="coerce").dt.date
    out["Valor"] = pd.to_numeric(out["Valor"], errors="coerce")
    out = out.dropna(subset=["Data", "Praça", "Valor"])

    return out


def _spot_status(praca: str) -> MasterFileStatus:
    path = get_spot_master_path(praca)

    exists = path.exists()
    rows = 0
    first_available = None
    last_available = None
    size_bytes = path.stat().st_size if exists else None

    if exists:
        try:
            df = read_master_spot(praca)
            rows = len(df)
            if not df.empty:
                first_available = pd.to_datetime(df["dt"], errors="coerce").min()
                last_available = pd.to_datetime(df["dt"], errors="coerce").max()
        except Exception:
            pass

    return MasterFileStatus(
        praca=praca,
        file_name=path.name,
        file_path=str(path),
        exists=exists,
        rows=rows,
        first_available=first_available,
        last_available=last_available,
        size_bytes=size_bytes,
    )


def _totais_status(praca: str) -> MasterFileStatus:
    path = get_totais_master_path(praca)

    exists = path.exists()
    rows = 0
    first_available = None
    last_available = None
    size_bytes = path.stat().st_size if exists else None

    if exists:
        try:
            df = read_master_totais(praca)
            rows = len(df)
            if not df.empty:
                first_available = pd.to_datetime(df["Data"], errors="coerce").min()
                last_available = pd.to_datetime(df["Data"], errors="coerce").max()
        except Exception:
            pass

    return MasterFileStatus(
        praca=praca,
        file_name=path.name,
        file_path=str(path),
        exists=exists,
        rows=rows,
        first_available=first_available,
        last_available=last_available,
        size_bytes=size_bytes,
    )


def get_masters_status() -> MastersStatusResponse:
    settings = get_settings()

    return MastersStatusResponse(
        success=True,
        message="Status dos mestres carregado.",
        data_dir=str(settings.resolved_data_dir),
        spot=[_spot_status(pr) for pr in PRACAS_FIXAS],
        totais=[_totais_status(pr) for pr in PRACAS_FIXAS],
    )
