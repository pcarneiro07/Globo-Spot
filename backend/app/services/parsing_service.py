# backend/app/services/parsing_service.py

import re
from datetime import time
from typing import Optional, Union

import pandas as pd

from app.core.constants import (
    DT_CANDIDATES,
    PRACA_PATTERNS,
    PT_MONTH,
)


def infer_praca_from_filename(name: str) -> Optional[str]:
    for rx, praca in PRACA_PATTERNS:
        if rx.search(str(name)):
            return praca
    return None


def infer_praca_from_text(value: Union[str, None]) -> Optional[str]:
    value = "" if value is None else str(value)
    for rx, praca in PRACA_PATTERNS:
        if rx.search(value):
            return praca
    return None


def norm_cols(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out.columns = [str(c).strip().lower() for c in out.columns]
    return out


def parse_datetime_series_robust(s: pd.Series) -> pd.Series:
    """
    Parse robusto para datetime, preservando ISO e BR.

    Detecta:
    - YYYY-MM-DD HH:MM[:SS]
    - YYYY-MM-DD
    - DD/MM/YYYY HH:MM[:SS]
    - DD/MM/YYYY
    """
    txt = s.astype(str).str.strip()

    if txt.empty:
        return pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")

    mask_iso_dt = txt.str.match(r"^\d{4}-\d{2}-\d{2}\s+\d{1,2}:\d{2}(:\d{2})?$", na=False)
    mask_iso_d = txt.str.match(r"^\d{4}-\d{2}-\d{2}$", na=False)
    mask_br_dt = txt.str.match(r"^\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}(:\d{2})?$", na=False)
    mask_br_d = txt.str.match(r"^\d{1,2}/\d{1,2}/\d{4}$", na=False)

    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")

    if mask_iso_dt.any():
        out.loc[mask_iso_dt] = pd.to_datetime(
            txt.loc[mask_iso_dt],
            errors="coerce",
            format="%Y-%m-%d %H:%M:%S",
        )

        still_na = mask_iso_dt & out.isna()
        if still_na.any():
            out.loc[still_na] = pd.to_datetime(
                txt.loc[still_na],
                errors="coerce",
                format="%Y-%m-%d %H:%M",
            )

    if mask_iso_d.any():
        out.loc[mask_iso_d] = pd.to_datetime(
            txt.loc[mask_iso_d],
            errors="coerce",
            format="%Y-%m-%d",
        )

    if mask_br_dt.any():
        out.loc[mask_br_dt] = pd.to_datetime(
            txt.loc[mask_br_dt],
            errors="coerce",
            dayfirst=True,
        )

    if mask_br_d.any():
        out.loc[mask_br_d] = pd.to_datetime(
            txt.loc[mask_br_d],
            errors="coerce",
            dayfirst=True,
        )

    unresolved = out.isna()
    if unresolved.any():
        auto = pd.to_datetime(txt.loc[unresolved], errors="coerce")
        out.loc[unresolved] = auto

        unresolved2 = out.isna()
        if unresolved2.any():
            out.loc[unresolved2] = pd.to_datetime(
                txt.loc[unresolved2],
                errors="coerce",
                dayfirst=True,
            )

    return out


def parse_date_series_robust(s: pd.Series) -> pd.Series:
    """
    Parse robusto para datas puras.
    Preserva ISO e BR sem inverter mês/dia.
    """
    txt = s.astype(str).str.strip()

    if txt.empty:
        return pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")

    mask_iso = txt.str.match(r"^\d{4}-\d{2}-\d{2}$", na=False)
    mask_br = txt.str.match(r"^\d{1,2}/\d{1,2}/\d{4}$", na=False)

    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")

    if mask_iso.any():
        out.loc[mask_iso] = pd.to_datetime(
            txt.loc[mask_iso],
            errors="coerce",
            format="%Y-%m-%d",
        )

    if mask_br.any():
        out.loc[mask_br] = pd.to_datetime(
            txt.loc[mask_br],
            errors="coerce",
            dayfirst=True,
        )

    unresolved = out.isna()
    if unresolved.any():
        auto = pd.to_datetime(txt.loc[unresolved], errors="coerce")
        out.loc[unresolved] = auto

        unresolved2 = out.isna()
        if unresolved2.any():
            out.loc[unresolved2] = pd.to_datetime(
                txt.loc[unresolved2],
                errors="coerce",
                dayfirst=True,
            )

    return out


def parse_ptbr_date_series(s: pd.Series) -> pd.Series:
    """
    Parse de datas como:
    11 de mar de 2026
    """
    txt = s.astype(str).str.lower().str.strip()
    txt = txt.str.replace(r"\.", "", regex=True).str.replace(r"\s+", " ", regex=True)

    m = txt.str.extract(r"^(?P<d>\d{1,2}) de (?P<mon>[a-z]{3}) de (?P<y>\d{4})$")
    ok = m["d"].notna() & m["mon"].notna() & m["y"].notna()

    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")

    if ok.any():
        d = m.loc[ok, "d"].astype(int)
        mon = m.loc[ok, "mon"].map(PT_MONTH)
        y = m.loc[ok, "y"].astype(int)

        out.loc[ok] = pd.to_datetime(
            {
                "year": y,
                "month": mon,
                "day": d,
            },
            errors="coerce",
        )

    return out


def ensure_dt(df: pd.DataFrame, source_name: str) -> pd.DataFrame:
    """
    Garante coluna dt no dataframe.
    """
    out = df.copy()

    drop_unnamed = [c for c in out.columns if str(c).lower().startswith("unnamed")]
    if drop_unnamed:
        out = out.drop(columns=drop_unnamed, errors="ignore")

    out = norm_cols(out)

    if "dt" in out.columns:
        out["dt"] = parse_datetime_series_robust(out["dt"])
        return out

    for cand in DT_CANDIDATES:
        if cand in out.columns:
            out["dt"] = parse_datetime_series_robust(out[cand])
            return out

    combos = [
        ("data", "hora"),
        ("date", "time"),
        ("dia", "horario"),
        ("data", "horario"),
    ]

    for c_date, c_time in combos:
        if c_date in out.columns and c_time in out.columns:
            out["dt"] = parse_datetime_series_robust(
                out[c_date].astype(str).str.strip()
                + " "
                + out[c_time].astype(str).str.strip()
            )
            return out

    raise KeyError(
        f"Não encontrei coluna de data/hora para criar 'dt' no arquivo: {source_name}. "
        f"Colunas encontradas: {list(out.columns)[:30]}"
    )


def parse_time_str(value: str, default_t: time) -> Optional[time]:
    value = "" if value is None else str(value).strip()

    if not value:
        return default_t

    if re.fullmatch(r"\d{4}", value):
        hh = int(value[:2])
        mm = int(value[2:])
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return time(hh, mm)
        return None

    m = re.fullmatch(r"(\d{1,2})(?::(\d{1,2}))?$", value)

    if not m:
        return None

    hh = int(m.group(1))
    mm = int(m.group(2)) if m.group(2) is not None else 0

    if 0 <= hh <= 23 and 0 <= mm <= 59:
        return time(hh, mm)

    return None


def hhmm_to_min(value: str, default_min: int = 0) -> int:
    value = "" if value is None else str(value).strip()

    if not value:
        return int(default_min)

    parts = value.split(":")
    try:
        hh = int(parts[0])
        mm = int(parts[1]) if len(parts) > 1 else 0

        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return hh * 60 + mm
    except Exception:
        pass

    return int(default_min)


def min_to_hhmm(value: Optional[int]) -> str:
    if value is None:
        return "—"

    try:
        m = int(value) % 1440
    except Exception:
        return "—"

    hh = m // 60
    mm = m % 60
    return f"{hh:02d}:{mm:02d}"


def fmt_int_dot(value: Optional[float]) -> str:
    if value is None or pd.isna(value):
        return "—"

    return f"{int(round(float(value))):,}".replace(",", ".")


def fmt_signed_int_dot(value: Optional[float]) -> str:
    if value is None or pd.isna(value):
        return "—"

    s = f"{int(round(abs(float(value)))):,}".replace(",", ".")
    return f"+{s}" if value >= 0 else f"-{s}"


def safe_pct(diff: Optional[float], base: Optional[float]) -> Optional[float]:
    if diff is None or base is None:
        return None

    if pd.isna(diff) or pd.isna(base) or base == 0:
        return None

    return float(diff / base * 100.0)


def clean_float(value) -> Optional[float]:
    if value is None:
        return None

    try:
        if pd.isna(value):
            return None
    except Exception:
        pass

    try:
        return float(value)
    except Exception:
        return None


def clean_int(value) -> Optional[int]:
    if value is None:
        return None

    try:
        if pd.isna(value):
            return None
    except Exception:
        pass

    try:
        return int(value)
    except Exception:
        return None
