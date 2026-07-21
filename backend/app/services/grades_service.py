# backend/app/services/grades_service.py

import datetime as dt
import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from app.core.config import get_settings
from app.core.constants import (
    FAIXAS_CONFIG,
    GRADE_REQUIRED_PROGRAM_COL,
    PRACA_COL_MAP,
)
from app.services.parsing_service import min_to_hhmm


GRADE_RAW_COLUMNS = [
    "day",
    "month",
    "year",
    "praca",
    "programa",
    "start_min",
    "end_min",
    "file",
]

GRADE_RESOLVED_COLUMNS = GRADE_RAW_COLUMNS + ["date"]


def extract_date_from_filename(name: str) -> Tuple[Optional[int], Optional[int], Optional[int]]:
    """
    Extrai data do nome do arquivo.

    Aceita formatos como:
    - 06-04-2026
    - 06.04.2026
    - 06_04_2026
    - 06042026
    """
    base = Path(name).stem

    m = re.search(r"(\d{1,2})[.\-_](\d{1,2})(?:[.\-_](\d{2,4}))?", base)

    if m:
        dd = int(m.group(1))
        mm = int(m.group(2))
        yy = m.group(3)

        if yy is not None:
            yy = int(yy)

            if yy < 100:
                yy += 2000

        return dd, mm, yy

    m2 = re.search(r"(\d{2})(\d{2})(\d{2,4})", base)

    if m2:
        dd = int(m2.group(1))
        mm = int(m2.group(2))
        yy = int(m2.group(3))

        if yy < 100:
            yy += 2000

        return dd, mm, yy

    return None, None, None


def coerce_time_cell(value) -> Optional[int]:
    """
    Converte células de horário da grade para minuto do dia.

    Importante:
    - "-" e vazios viram None.
    - Isso replica o comportamento antigo: se não tem início/fim,
      a ocorrência simplesmente não entra.
    """
    if value is None:
        return None

    if isinstance(value, float) and np.isnan(value):
        return None

    if isinstance(value, dt.time):
        return value.hour * 60 + value.minute

    if isinstance(value, (dt.datetime, pd.Timestamp)):
        value = pd.to_datetime(value)
        return int(value.hour) * 60 + int(value.minute)

    # Excel pode armazenar horário como fração do dia.
    if isinstance(value, (int, float)) and 0 <= float(value) <= 2:
        total_minutes = int(round(float(value) * 24 * 60))
        return total_minutes % 1440

    s = str(value).strip()

    if not s:
        return None

    if s in {"-", "–", "—"}:
        return None

    m = re.match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$", s)

    if m:
        hh = int(m.group(1))
        mm = int(m.group(2))

        if 0 <= hh <= 29 and 0 <= mm <= 59:
            hh = hh % 24
            return hh * 60 + mm

    m2 = re.match(r"^(\d{3,4})$", s)

    if m2:
        x = m2.group(1)

        if len(x) == 3:
            hh = int(x[0])
            mm = int(x[1:])
        else:
            hh = int(x[:2])
            mm = int(x[2:])

        if 0 <= hh <= 29 and 0 <= mm <= 59:
            hh = hh % 24
            return hh * 60 + mm

    return None


@lru_cache(maxsize=1)
def load_all_grades_raw() -> pd.DataFrame:
    """
    Lê todos os XLSX de grade em data/grades.

    Esta função permanece como fallback CSV/Excel.

    Quando GLOBOSPOT_DATA_BACKEND=synapse, a leitura da grade acontece
    em load_grades_for_years(), via SynapseRepository.
    """
    settings = get_settings()
    grades_dir = settings.grades_dir

    if not grades_dir.exists():
        return pd.DataFrame(columns=GRADE_RAW_COLUMNS)

    files = sorted(list(grades_dir.glob("*.xlsx")))

    if not files:
        return pd.DataFrame(columns=GRADE_RAW_COLUMNS)

    rows = []

    for path in files:
        dd, mm, yy = extract_date_from_filename(path.name)

        if dd is None or mm is None:
            continue

        try:
            xls = pd.ExcelFile(path)
            df0 = None

            for sheet in xls.sheet_names:
                dfx = xls.parse(sheet)

                if dfx is None or dfx.empty:
                    continue

                cols_up = [str(c).strip().upper() for c in dfx.columns]

                if GRADE_REQUIRED_PROGRAM_COL in cols_up:
                    df0 = dfx
                    break

            if df0 is None or df0.empty:
                continue

            df0.columns = [str(c).strip() for c in df0.columns]

            prog_col = None

            for col in df0.columns:
                if str(col).strip().upper() == GRADE_REQUIRED_PROGRAM_COL:
                    prog_col = col
                    break

            if prog_col is None:
                continue

            for sigla, praca in PRACA_COL_MAP.items():
                c_ini = f"{sigla} - INÍCIO"
                c_fim = f"{sigla} - FINAL"

                if c_ini not in df0.columns or c_fim not in df0.columns:
                    continue

                for _, row in df0.iterrows():
                    prog = row.get(prog_col)

                    if prog is None or (isinstance(prog, float) and np.isnan(prog)):
                        continue

                    prog = str(prog).strip()

                    if not prog:
                        continue

                    smin = coerce_time_cell(row.get(c_ini))
                    emin = coerce_time_cell(row.get(c_fim))

                    if smin is None or emin is None:
                        continue

                    smin = int(smin)
                    emin = int(emin)

                    if emin < smin:
                        smin, emin = emin, smin

                    rows.append(
                        {
                            "day": dd,
                            "month": mm,
                            "year": yy,
                            "praca": praca,
                            "programa": prog,
                            "start_min": int(smin),
                            "end_min": int(emin),
                            "file": path.name,
                        }
                    )

        except Exception:
            continue

    if not rows:
        return pd.DataFrame(columns=GRADE_RAW_COLUMNS)

    return pd.DataFrame(rows)


def clear_grades_cache() -> None:
    load_all_grades_raw.cache_clear()


def resolve_grade_dates(df_g: pd.DataFrame, years_try: List[int]) -> pd.DataFrame:
    if df_g is None or df_g.empty:
        return pd.DataFrame(columns=GRADE_RESOLVED_COLUMNS)

    out = df_g.copy()
    out["date"] = pd.NaT

    has_year = out["year"].notna()

    if has_year.any():
        out.loc[has_year, "date"] = pd.to_datetime(
            dict(
                year=out.loc[has_year, "year"].astype(int),
                month=out.loc[has_year, "month"].astype(int),
                day=out.loc[has_year, "day"].astype(int),
            ),
            errors="coerce",
        )

    need = out["date"].isna()

    if need.any():
        for year in years_try:
            if not need.any():
                break

            cand = pd.to_datetime(
                dict(
                    year=year,
                    month=out.loc[need, "month"].astype(int),
                    day=out.loc[need, "day"].astype(int),
                ),
                errors="coerce",
            )

            ok = cand.notna()
            idx = out.loc[need].index[ok]
            out.loc[idx, "date"] = cand.loc[ok]
            need = out["date"].isna()

    out = out[out["date"].notna()].copy()
    out["date"] = pd.to_datetime(out["date"]).dt.date

    return out


def load_grades_for_years(years_try: List[int]) -> pd.DataFrame:
    """
    Carrega grades conforme a fonte ativa.

    CSV:
    - lê data/grades/*.xlsx

    Synapse:
    - lê std.grades
    - já devolve a grade no formato normalizado
    """
    settings = get_settings()

    if settings.use_synapse:
        try:
            from app.repositories.factory import get_repository

            repo = get_repository()
            return repo.get_grades_for_years(years_try)
        except Exception:
            return pd.DataFrame(columns=GRADE_RESOLVED_COLUMNS)

    raw = load_all_grades_raw()
    return resolve_grade_dates(raw, years_try)


def apply_grade_filters(
    df_g: pd.DataFrame,
    praca: str,
    start_date: dt.date,
    end_date: dt.date,
    dow_idx: List[int],
    min_start: Optional[int],
    min_end: Optional[int],
) -> pd.DataFrame:
    """
    Aplica filtros na grade replicando a lógica antiga.

    Importante:
    - filtra por sobreposição com a faixa horária;
    - NÃO recorta start_min/end_min;
    - isso preserva o horário original/médio do programa para plot.
    """
    if df_g is None or df_g.empty:
        return pd.DataFrame(columns=["date", "praca", "programa", "start_min", "end_min", "file"])

    out = df_g.copy()

    out["date"] = pd.to_datetime(out["date"], errors="coerce").dt.date
    out["start_min"] = pd.to_numeric(out["start_min"], errors="coerce")
    out["end_min"] = pd.to_numeric(out["end_min"], errors="coerce")

    out = out.dropna(subset=["date", "start_min", "end_min"])

    out = out[
        (out["praca"] == praca)
        & (out["date"] >= start_date)
        & (out["date"] <= end_date)
    ].copy()

    if dow_idx:
        out = out[out["date"].apply(lambda d: d.weekday()).isin(dow_idx)]

    if (min_start is not None) or (min_end is not None):
        lo = 0 if min_start is None else int(min_start)
        hi = 24 * 60 - 1 if min_end is None else int(min_end)

        out = out[
            (out["start_min"] <= hi)
            & (out["end_min"] >= lo)
        ].copy()

    return out


def avg_window_from_grade(df_grade_prog: pd.DataFrame) -> Optional[Tuple[int, int]]:
    """
    Média simples dos horários da grade.

    Essa é a regra antiga para plotar a faixa no gráfico de Programas:
    - média dos inícios;
    - média dos fins.
    """
    if df_grade_prog is None or df_grade_prog.empty:
        return None

    s = pd.to_numeric(df_grade_prog["start_min"], errors="coerce").dropna()
    e = pd.to_numeric(df_grade_prog["end_min"], errors="coerce").dropna()

    if s.empty or e.empty:
        return None

    return int(round(s.mean())), int(round(e.mean()))


def build_program_color_map_for_praca(base_key: str) -> Dict[str, str]:
    cfg = FAIXAS_CONFIG.get(base_key, {})
    out: Dict[str, str] = {}

    def map_period(bands_key: str, cards_key: str):
        bands = cfg.get(bands_key, []) or []
        cards = cfg.get(cards_key, []) or []

        idx_cards = {
            (c.get("ini"), c.get("fim")): c.get("prog")
            for c in cards
            if c.get("ini") and c.get("fim") and c.get("prog")
        }

        for band in bands:
            ini = band.get("ini")
            fim = band.get("fim")
            cor = band.get("cor")
            prog = idx_cards.get((ini, fim))

            if prog and cor:
                out[str(prog)] = str(cor)

    map_period("weekday", "cards_weekday")
    map_period("sabado", "cards_sabado")
    map_period("domingo", "cards_domingo")

    return out


def grade_occurrences_to_program_window(
    programa: str,
    start_min: int,
    end_min: int,
    color: Optional[str] = None,
) -> dict:
    return {
        "programa": str(programa),
        "start_min": int(start_min),
        "end_min": int(end_min),
        "start_label": min_to_hhmm(int(start_min)),
        "end_label": min_to_hhmm(int(end_min)),
        "color": color,
    }