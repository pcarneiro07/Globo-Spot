# backend/app/services/totais_service.py

from datetime import date, timedelta
from typing import Optional

import numpy as np
import pandas as pd

from app.core.constants import EVENTO_16QAM
from app.core.schemas import (
    MonthlySeriesPoint,
    TotaisMensalRequest,
    TotaisMensalResponse,
    TotaisSemanalRequest,
    TotaisSemanalResponse,
    WeeklySeriesPoint,
)
from app.repositories.factory import get_repository
from app.services.filters_service import build_kpi_comparison


MONTH_NAMES = [
    "Jan.",
    "Fev.",
    "Mar.",
    "Abr.",
    "Mai.",
    "Jun.",
    "Jul.",
    "Ago.",
    "Set.",
    "Out.",
    "Nov.",
    "Dez.",
]


def _first_sunday_of_year(year: int) -> date:
    y0 = date(year, 1, 1)
    add = (6 - y0.weekday()) % 7
    return y0 + timedelta(days=add)


def custom_week_of_year(d: date) -> int:
    year = d.year
    first_sun = _first_sunday_of_year(year)

    if d <= first_sun:
        return 1

    start_week2 = first_sun + timedelta(days=1)
    delta_days = (d - start_week2).days

    return 2 + (delta_days // 7)


def custom_week_range(year: int, week: int) -> tuple[date, date]:
    y0 = date(year, 1, 1)
    first_sun = _first_sunday_of_year(year)
    y_end = date(year, 12, 31)

    if week == 1:
        return y0, min(first_sun, y_end)

    start_week2 = first_sun + timedelta(days=1)
    start = start_week2 + timedelta(days=7 * (week - 2))
    end = start + timedelta(days=6)

    if start > y_end:
        return start, start

    return start, min(end, y_end)


def week_label(year: int, week: int) -> str:
    a, b = custom_week_range(year, week)
    return f"{a:%d/%m} a {b:%d/%m} — Semana {week:02d}"


def build_weekly_series(df: pd.DataFrame, year: int) -> pd.DataFrame:
    tmp = df.copy()
    tmp["Data"] = pd.to_datetime(tmp["Data"], errors="coerce", dayfirst=True).dt.date
    tmp["Valor"] = pd.to_numeric(tmp["Valor"], errors="coerce")
    tmp = tmp.dropna(subset=["Data", "Valor"])
    tmp = tmp[tmp["Data"].apply(lambda d: d.year) == year].copy()

    if tmp.empty:
        return pd.DataFrame(columns=["week", "week_start", "week_end", "mean_val"])

    tmp["week"] = tmp["Data"].apply(custom_week_of_year)

    out = (
        tmp.groupby("week", as_index=False)["Valor"]
        .mean()
        .rename(columns={"Valor": "mean_val"})
    )

    out["week_start"] = out["week"].apply(lambda w: custom_week_range(year, int(w))[0])
    out["week_end"] = out["week"].apply(lambda w: custom_week_range(year, int(w))[1])

    return out.sort_values("week")


def _prepare_totais_praca(praca: str) -> Optional[pd.DataFrame]:
    """
    Carrega TVs Totais da fonte ativa.

    CSV:
    - usa fallback local via CsvRepository.

    Synapse:
    - consulta apenas a praça pedida.
    """
    repo = get_repository()

    try:
        df = repo.get_tvs_totais_praca(praca=praca)
    except AttributeError:
        # Compatibilidade caso o CsvRepository ainda não tenha o método.
        from app.services.masters_service import load_tvs_totais_masters

        df_all = load_tvs_totais_masters()

        if df_all is None or df_all.empty:
            return None

        df = df_all[df_all["Praça"] == praca].copy()

    except Exception:
        return None

    if df is None or df.empty:
        return None

    df = df[df["Praça"] == praca].copy()

    if df.empty:
        return None

    ddt = pd.to_datetime(df["Data"], errors="coerce", dayfirst=True)
    df["year"] = ddt.dt.year
    df["month"] = ddt.dt.month
    df["Valor"] = pd.to_numeric(df["Valor"], errors="coerce")
    df = df.dropna(subset=["year", "month", "Valor", "Data"])

    return df


def get_totais_mensal(request: TotaisMensalRequest) -> TotaisMensalResponse:
    df = _prepare_totais_praca(request.praca)

    if df is None or df.empty:
        return TotaisMensalResponse(
            success=False,
            message="Sem dados de TVs Totais para a praça selecionada.",
            praca=request.praca,
            year_cur=request.year_cur or 0,
            year_prev=request.year_prev or 0,
            kpi=build_kpi_comparison(None, None),
            series=[],
        )

    year_cur = int(request.year_cur or df["year"].max())
    year_prev = int(request.year_prev or (year_cur - 1))

    monthly = df.groupby(["year", "month"])["Valor"].mean().reset_index()
    months = list(range(1, 13))

    m_cur = monthly[monthly["year"] == year_cur].set_index("month")["Valor"].reindex(months)
    m_prev = monthly[monthly["year"] == year_prev].set_index("month")["Valor"].reindex(months)

    y_cur = float(df[df["year"] == year_cur]["Valor"].mean()) if (df["year"] == year_cur).any() else np.nan
    y_prev = float(df[df["year"] == year_prev]["Valor"].mean()) if (df["year"] == year_prev).any() else np.nan

    series = []

    for idx, month in enumerate(months):
        series.append(
            MonthlySeriesPoint(
                month=month,
                month_label=MONTH_NAMES[idx],
                current_value=None if pd.isna(m_cur.loc[month]) else float(m_cur.loc[month]),
                previous_value=None if pd.isna(m_prev.loc[month]) else float(m_prev.loc[month]),
            )
        )

    return TotaisMensalResponse(
        success=True,
        message="Série mensal calculada.",
        praca=request.praca,
        year_cur=year_cur,
        year_prev=year_prev,
        kpi=build_kpi_comparison(y_cur, y_prev),
        series=series,
    )


def _get_16qam_week(praca: str, year_cur: int) -> Optional[int]:
    key = praca.lower()

    event_date_str = None

    if "campinas" in key:
        event_date_str = EVENTO_16QAM.get("campinas")
    elif "central" in key:
        event_date_str = EVENTO_16QAM.get("central")
    elif "ribeirao" in key or "ribeirão" in key:
        event_date_str = EVENTO_16QAM.get("ribeirao")
    elif "sul" in key and "minas" in key:
        event_date_str = EVENTO_16QAM.get("sul-de-minas")

    if not event_date_str:
        return None

    d = pd.to_datetime(event_date_str, errors="coerce")

    if pd.isna(d):
        return None

    if int(d.year) != year_cur:
        return None

    return int(custom_week_of_year(d.date()))


def get_totais_semanal(request: TotaisSemanalRequest) -> TotaisSemanalResponse:
    df = _prepare_totais_praca(request.praca)

    if df is None or df.empty:
        return TotaisSemanalResponse(
            success=False,
            message="Sem dados de TVs Totais para a praça selecionada.",
            praca=request.praca,
            year_cur=request.year_cur or 0,
            year_prev=(request.year_cur or 1) - 1,
            week_ref=request.week_ref or 0,
            comparison_mode=request.comparison_mode,
            kpi=build_kpi_comparison(None, None),
            series=[],
        )

    year_cur = int(request.year_cur or df["year"].max())
    year_prev = year_cur - 1

    wk_cur = build_weekly_series(df[["Data", "Valor"]], year_cur)
    wk_prev = build_weekly_series(df[["Data", "Valor"]], year_prev)

    if wk_cur.empty:
        return TotaisSemanalResponse(
            success=False,
            message="Ano de referência sem semanas disponíveis.",
            praca=request.praca,
            year_cur=year_cur,
            year_prev=year_prev,
            week_ref=request.week_ref or 0,
            comparison_mode=request.comparison_mode,
            kpi=build_kpi_comparison(None, None),
            series=[],
        )

    available_weeks = sorted(wk_cur["week"].dropna().astype(int).unique().tolist())
    week_ref = int(request.week_ref or available_weeks[-1])

    if not (wk_cur["week"] == week_ref).any():
        week_ref = available_weeks[-1]

    v_ref = float(wk_cur[wk_cur["week"] == week_ref]["mean_val"].iloc[0])

    if request.comparison_mode == "mesma_semana_ano_anterior":
        if not wk_prev.empty and (wk_prev["week"] == week_ref).any():
            v_comp = float(wk_prev[wk_prev["week"] == week_ref]["mean_val"].iloc[0])
        else:
            v_comp = np.nan
    else:
        prev_week = week_ref - 1

        if prev_week >= 1 and (wk_cur["week"] == prev_week).any():
            v_comp = float(wk_cur[wk_cur["week"] == prev_week]["mean_val"].iloc[0])
        else:
            v_comp = np.nan

    weeks_all = list(range(1, 53))

    y_cur = pd.Series(index=weeks_all, dtype=float)
    for _, row in wk_cur.iterrows():
        ww = int(row["week"])
        if 1 <= ww <= 52:
            y_cur.loc[ww] = float(row["mean_val"])

    y_prev = pd.Series(index=weeks_all, dtype=float)
    for _, row in wk_prev.iterrows():
        ww = int(row["week"])
        if 1 <= ww <= 52:
            y_prev.loc[ww] = float(row["mean_val"])

    w_16qam = _get_16qam_week(request.praca, year_cur)

    series = []

    for week in weeks_all:
        cur_v = y_cur.loc[week]
        prev_v = y_prev.loc[week]

        series.append(
            WeeklySeriesPoint(
                week=week,
                week_label=week_label(year_cur, week),
                current_value=None if pd.isna(cur_v) else float(cur_v),
                previous_value=None if pd.isna(prev_v) else float(prev_v),
                is_selected=week == week_ref,
                is_16qam_event=(w_16qam == week),
            )
        )

    return TotaisSemanalResponse(
        success=True,
        message="Série semanal calculada.",
        praca=request.praca,
        year_cur=year_cur,
        year_prev=year_prev,
        week_ref=week_ref,
        comparison_mode=request.comparison_mode,
        kpi=build_kpi_comparison(v_ref, v_comp),
        series=series,
    )