# backend/app/services/diario_service.py

from __future__ import annotations

import re
import unicodedata

import numpy as np
import pandas as pd

from app.core.constants import TVS_UNICAS_METRIC_COL
from app.core.schemas import (
    DiarioDaypartRow,
    DiarioProgramChart,
    DiarioProgramRow,
    DiarioRequest,
    DiarioResponse,
    TimeSeriesPoint,
)
from app.repositories.factory import get_repository
from app.services.filters_service import add_time_keys
from app.services.grades_service import (
    apply_grade_filters,
    avg_window_from_grade,
    build_program_color_map_for_praca,
    load_grades_for_years,
)
from app.services.parsing_service import clean_float, min_to_hhmm, safe_pct


DIARIO_START_MIN = 4 * 60
DIARIO_END_MIN = 23 * 60 + 59
DIARIO_CHART_PADDING_MIN = 15

PROGRAMAS_JORNALISMO = [
    "Bom Dia Cidade",
    "EPTV1",
    "Globo Esporte",
    "EPTV2",
]

PROGRAMAS_ENTRETENIMENTO = [
    "EP Agro",
    "Mais Caminhos",
    "Terra da Gente",
    "Espia Só",
]

# A ordem preserva a sequência preferencial dos gráficos. A lista final é
# sempre a interseção destes candidatos com a grade filtrada da referência.
DIARIO_TARGET_PROGRAMS = [
    *PROGRAMAS_JORNALISMO,
    *PROGRAMAS_ENTRETENIMENTO,
]

DIARIO_PROGRAM_ALIASES = {
    "Bom Dia Cidade": {"bomdiacidade"},
    "EPTV1": {"eptv1"},
    "Globo Esporte": {"globoesporte"},
    "EPTV2": {"eptv2"},
    "EP Agro": {"epagro"},
    "Mais Caminhos": {"maiscaminhos"},
    "Terra da Gente": {"terradagente"},
    "Espia Só": {"espiaso"},
}

DIARIO_PROGRAM_FALLBACK_COLORS = {
    "Bom Dia Cidade": "#2563EB",
    "EPTV1": "#7C3AED",
    "Globo Esporte": "#059669",
    "EPTV2": "#EA580C",
    "EP Agro": "#0F766E",
    "Mais Caminhos": "#0891B2",
    "Terra da Gente": "#65A30D",
    "Espia Só": "#DB2777",
}


def _years_try_from_filters(filters) -> list[int]:
    years: list[int] = []

    for year in [
        int(filters.ref_start.year),
        int(filters.ref_end.year),
        int(filters.comp_start.year),
        int(filters.comp_end.year),
    ]:
        if year not in years:
            years.append(year)

    return years


def _clean_program_display(value: object) -> str:
    if value is None:
        return ""

    text = str(value).replace("\u00a0", " ")
    text = "".join(
        " " if unicodedata.category(char) == "Cf" else char
        for char in text
    )

    return " ".join(text.strip().split())


def _normalize_program_name(value: object) -> str:
    text = _clean_program_display(value)

    if not text:
        return ""

    text = unicodedata.normalize("NFKD", text)
    text = "".join(
        char for char in text
        if not unicodedata.combining(char)
    )
    text = text.casefold()

    return re.sub(r"[^a-z0-9]+", "", text)


def _with_program_key(df_grade: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(df_grade, pd.DataFrame):
        return pd.DataFrame(
            columns=["_program_display", "_program_key"]
        )

    out = df_grade.copy()

    if "programa" not in out.columns:
        out["_program_display"] = pd.Series(
            index=out.index,
            dtype="object",
        )
        out["_program_key"] = pd.Series(
            index=out.index,
            dtype="object",
        )
        return out.iloc[0:0].copy()

    out["_program_display"] = out["programa"].map(
        _clean_program_display
    )
    out["_program_key"] = out["programa"].map(
        _normalize_program_name
    )

    return out[
        out["_program_key"].notna()
        & out["_program_key"].ne("")
    ].copy()


def _reference_display_name(g_ref_program: pd.DataFrame) -> str:
    if g_ref_program is None or g_ref_program.empty:
        return ""

    values = g_ref_program["_program_display"].dropna().astype(str)
    values = values[values.str.strip().ne("")]

    if values.empty:
        return ""

    counts = values.value_counts()
    max_count = int(counts.max())
    candidates = set(
        counts[counts == max_count].index.tolist()
    )

    ordered = g_ref_program.copy()
    ordered["date"] = pd.to_datetime(
        ordered["date"],
        errors="coerce",
    )
    ordered["start_min"] = pd.to_numeric(
        ordered["start_min"],
        errors="coerce",
    )
    ordered = ordered.sort_values(
        ["date", "start_min"],
        na_position="last",
    )

    for value in ordered["_program_display"].dropna().astype(str):
        if value in candidates and value.strip():
            return value

    return str(values.iloc[0])


def _consolidate_occurrences(
    df_program: pd.DataFrame,
) -> pd.DataFrame:
    columns = ["date", "start_min", "end_min"]

    if df_program is None or df_program.empty:
        return pd.DataFrame(columns=columns)

    out = df_program[columns].copy()
    out["date"] = pd.to_datetime(
        out["date"],
        errors="coerce",
    ).dt.date
    out["start_min"] = pd.to_numeric(
        out["start_min"],
        errors="coerce",
    )
    out["end_min"] = pd.to_numeric(
        out["end_min"],
        errors="coerce",
    )
    out = out.dropna(subset=columns)

    if out.empty:
        return pd.DataFrame(columns=columns)

    out["start_min"] = out["start_min"].astype(int)
    out["end_min"] = out["end_min"].astype(int)

    starts = out[["start_min", "end_min"]].min(axis=1)
    ends = out[["start_min", "end_min"]].max(axis=1)
    out["start_min"] = starts.astype(int)
    out["end_min"] = ends.astype(int)

    out = (
        out.drop_duplicates(subset=columns)
        .sort_values(columns)
        .reset_index(drop=True)
    )

    merged_rows: list[dict] = []

    for date_value, group in out.groupby("date", sort=True):
        current_start: int | None = None
        current_end: int | None = None

        for row in group.itertuples(index=False):
            start_min = int(row.start_min)
            end_min = int(row.end_min)

            if current_start is None or current_end is None:
                current_start = start_min
                current_end = end_min
                continue

            if start_min <= current_end + 1:
                current_end = max(current_end, end_min)
                continue

            merged_rows.append(
                {
                    "date": date_value,
                    "start_min": current_start,
                    "end_min": current_end,
                }
            )

            current_start = start_min
            current_end = end_min

        if current_start is not None and current_end is not None:
            merged_rows.append(
                {
                    "date": date_value,
                    "start_min": current_start,
                    "end_min": current_end,
                }
            )

    if not merged_rows:
        return pd.DataFrame(columns=columns)

    return pd.DataFrame(
        merged_rows,
        columns=columns,
    ).sort_values(columns)


def _program_rows_for_target(
    df_grade: pd.DataFrame,
    target_program: str,
) -> pd.DataFrame:
    if df_grade is None or df_grade.empty:
        return pd.DataFrame(
            columns=getattr(df_grade, "columns", [])
        )

    keyed = (
        df_grade
        if "_program_key" in df_grade.columns
        else _with_program_key(df_grade)
    )

    aliases = DIARIO_PROGRAM_ALIASES.get(
        target_program,
        {_normalize_program_name(target_program)},
    )

    return keyed[
        keyed["_program_key"].isin(aliases)
    ].copy()


def _load_spot_periods_for_diario(request: DiarioRequest):
    repo = get_repository()

    try:
        df_ref = repo.get_tvs_unicas_period(
            praca=request.praca,
            start=request.filters.ref_start,
            end=request.filters.ref_end,
            dow_idx=request.filters.dow_idx,
            min_start=DIARIO_START_MIN,
            min_end=DIARIO_END_MIN,
        )

        df_comp = repo.get_tvs_unicas_period(
            praca=request.praca,
            start=request.filters.comp_start,
            end=request.filters.comp_end,
            dow_idx=request.filters.dow_idx,
            min_start=DIARIO_START_MIN,
            min_end=DIARIO_END_MIN,
        )

    except Exception as error:
        return (
            None,
            None,
            "Erro ao consultar TVs Únicas na fonte de dados "
            f"ativa: {error}",
        )

    if df_ref is None or df_ref.empty:
        return (
            None,
            None,
            "Sem dados no período de referência para os filtros "
            "selecionados.",
        )

    if df_comp is None or df_comp.empty:
        return (
            None,
            None,
            "Sem dados no período comparativo para os filtros "
            "selecionados.",
        )

    return add_time_keys(df_ref), add_time_keys(df_comp), None


def _remove_programas_madrugada_diario(
    df_grade: pd.DataFrame,
) -> pd.DataFrame:
    if df_grade is None or df_grade.empty:
        return df_grade

    out = df_grade.copy()
    out["start_min"] = pd.to_numeric(
        out["start_min"],
        errors="coerce",
    )

    return out[
        out["start_min"].notna()
        & (out["start_min"] >= DIARIO_START_MIN)
    ].copy()


def _program_mean_by_occurrences(
    df_period: pd.DataFrame,
    occ: pd.DataFrame,
    metric_col: str = TVS_UNICAS_METRIC_COL,
) -> tuple[float, pd.DataFrame]:
    empty_details = pd.DataFrame(
        columns=[
            "date",
            "start_min",
            "end_min",
            "n_minutos",
            "mean",
        ]
    )

    if df_period is None or df_period.empty or occ is None or occ.empty:
        return np.nan, empty_details

    occ2 = _consolidate_occurrences(occ)

    if occ2.empty:
        return np.nan, empty_details

    rows: list[dict] = []

    for row in occ2.itertuples(index=False):
        date_value = row.date
        start_min = int(row.start_min)
        end_min = int(row.end_min)

        df_day = df_period[
            df_period["_date"] == date_value
        ]

        tmp = df_day[
            (df_day["_minute_of_day"] >= start_min)
            & (df_day["_minute_of_day"] <= end_min)
        ]

        rows.append(
            {
                "date": date_value,
                "start_min": start_min,
                "end_min": end_min,
                "n_minutos": int(len(tmp)),
                "mean": (
                    float(tmp[metric_col].mean())
                    if not tmp.empty
                    else np.nan
                ),
            }
        )

    details = pd.DataFrame(rows)

    if details.empty:
        return np.nan, empty_details

    details = details.sort_values(
        ["date", "start_min", "end_min"]
    )

    mean_period = (
        float(details["mean"].mean())
        if details["mean"].notna().any()
        else np.nan
    )

    return mean_period, details


def _calc_window_mean(
    df_period: pd.DataFrame,
    start_min: int,
    end_min: int,
    metric_col: str = TVS_UNICAS_METRIC_COL,
) -> float:
    if df_period is None or df_period.empty:
        return np.nan

    tmp = df_period[
        (df_period["_minute_of_day"] >= int(start_min))
        & (df_period["_minute_of_day"] <= int(end_min))
    ]

    if tmp.empty:
        return np.nan

    return float(tmp[metric_col].mean())


def _build_daypart_row(
    label: str,
    intervalo: str,
    start_min: int,
    end_min: int,
    df_ref: pd.DataFrame,
    df_comp: pd.DataFrame,
) -> DiarioDaypartRow:
    ref_value = _calc_window_mean(
        df_ref,
        start_min,
        end_min,
    )
    comp_value = _calc_window_mean(
        df_comp,
        start_min,
        end_min,
    )

    delta_abs = (
        ref_value - comp_value
        if pd.notna(ref_value) and pd.notna(comp_value)
        else np.nan
    )

    return DiarioDaypartRow(
        faixa=label,
        intervalo=intervalo,
        start_min=int(start_min),
        end_min=int(end_min),
        ref_value=clean_float(ref_value),
        comp_value=clean_float(comp_value),
        delta_abs=clean_float(delta_abs),
        delta_pct=clean_float(
            safe_pct(delta_abs, comp_value)
        ),
    )


def _mean_curve(
    df_period: pd.DataFrame,
    start_min: int,
    end_min: int,
    metric_col: str = TVS_UNICAS_METRIC_COL,
) -> pd.Series:
    if df_period is None or df_period.empty:
        return pd.Series(dtype=float)

    tmp = df_period[
        (df_period["_minute_of_day"] >= int(start_min))
        & (df_period["_minute_of_day"] <= int(end_min))
    ].copy()

    if tmp.empty:
        return pd.Series(dtype=float)

    curve = (
        tmp.groupby("_minute_of_day", dropna=True)[metric_col]
        .mean()
        .sort_index()
        .astype(float)
    )
    curve.index = curve.index.astype(int)

    return curve


def _build_curve_points(
    ref_curve: pd.Series,
    comp_curve: pd.Series,
    start_min: int,
    end_min: int,
) -> list[TimeSeriesPoint]:
    return [
        TimeSeriesPoint(
            minute=minute,
            label=min_to_hhmm(minute),
            ref_value=clean_float(
                ref_curve.get(minute, np.nan)
            ),
            comp_value=clean_float(
                comp_curve.get(minute, np.nan)
            ),
        )
        for minute in range(
            int(start_min),
            int(end_min) + 1,
        )
    ]


def _get_program_color(
    program_name: str,
    color_map: dict[str, str],
) -> str:
    if program_name in color_map:
        return str(color_map[program_name])

    normalized_target = _normalize_program_name(program_name)

    for candidate_name, candidate_color in color_map.items():
        if _normalize_program_name(candidate_name) == normalized_target:
            return str(candidate_color)

    return DIARIO_PROGRAM_FALLBACK_COLORS.get(
        program_name,
        "#2563EB",
    )


def _allowed_target_programs(praca: str) -> list[str]:
    journalism_programs = list(PROGRAMAS_JORNALISMO)

    if praca == "Eptv Sul De Minas":
        journalism_programs = [
            program
            for program in journalism_programs
            if program != "Globo Esporte"
        ]

    return [
        *journalism_programs,
        *PROGRAMAS_ENTRETENIMENTO,
    ]


def _build_program_charts(
    request: DiarioRequest,
    g_ref: pd.DataFrame,
    g_comp: pd.DataFrame,
    df_ref: pd.DataFrame,
    df_comp: pd.DataFrame,
) -> list[DiarioProgramChart]:
    base_key = request.praca.replace("Eptv ", "").strip()
    color_map = build_program_color_map_for_praca(base_key)
    charts: list[DiarioProgramChart] = []

    for target_program in _allowed_target_programs(request.praca):
        g_ref_program = _program_rows_for_target(
            g_ref,
            target_program,
        )

        # A referência decide se o gráfico existe.
        if g_ref_program.empty:
            continue

        occ_ref = _consolidate_occurrences(g_ref_program)

        if occ_ref.empty:
            continue

        avg_window = avg_window_from_grade(occ_ref)

        if not avg_window:
            continue

        start_min, end_min = map(int, avg_window)

        if end_min < start_min:
            start_min, end_min = end_min, start_min

        chart_start_min = max(
            DIARIO_START_MIN,
            start_min - DIARIO_CHART_PADDING_MIN,
        )
        chart_end_min = min(
            DIARIO_END_MIN,
            end_min + DIARIO_CHART_PADDING_MIN,
        )

        g_comp_program = _program_rows_for_target(
            g_comp,
            target_program,
        )
        occ_comp = _consolidate_occurrences(g_comp_program)

        ref_value, details_ref = _program_mean_by_occurrences(
            df_ref,
            occ_ref,
        )
        comp_value, details_comp = _program_mean_by_occurrences(
            df_comp,
            occ_comp,
        )

        delta_abs = (
            ref_value - comp_value
            if pd.notna(ref_value) and pd.notna(comp_value)
            else np.nan
        )

        charts.append(
            DiarioProgramChart(
                programa=target_program,
                hora_inicio=min_to_hhmm(start_min),
                hora_fim=min_to_hhmm(end_min),
                start_min=start_min,
                end_min=end_min,
                chart_start_min=chart_start_min,
                chart_end_min=chart_end_min,
                chart_start_label=min_to_hhmm(chart_start_min),
                chart_end_label=min_to_hhmm(chart_end_min),
                color=_get_program_color(
                    target_program,
                    color_map,
                ),
                ref_value=clean_float(ref_value),
                comp_value=clean_float(comp_value),
                delta_abs=clean_float(delta_abs),
                delta_pct=clean_float(
                    safe_pct(delta_abs, comp_value)
                ),
                qtd_dias_ref=(
                    int(details_ref["date"].nunique())
                    if not details_ref.empty
                    else 0
                ),
                qtd_dias_comp=(
                    int(details_comp["date"].nunique())
                    if not details_comp.empty
                    else 0
                ),
                curve=_build_curve_points(
                    ref_curve=_mean_curve(
                        df_ref,
                        chart_start_min,
                        chart_end_min,
                    ),
                    comp_curve=_mean_curve(
                        df_comp,
                        chart_start_min,
                        chart_end_min,
                    ),
                    start_min=chart_start_min,
                    end_min=chart_end_min,
                ),
            )
        )

    return charts


def get_diario(request: DiarioRequest) -> DiarioResponse:
    df_ref, df_comp, error = _load_spot_periods_for_diario(
        request
    )

    if error:
        return DiarioResponse(
            success=False,
            message=error,
            praca=request.praca,
            filters=request.filters,
            programas=[],
            faixas_horarias=[],
            program_charts=[],
        )

    years_try = _years_try_from_filters(request.filters)
    df_grades = load_grades_for_years(years_try)

    if df_grades.empty:
        return DiarioResponse(
            success=False,
            message=(
                "Não encontrei grades válidas para a fonte "
                "de dados ativa."
            ),
            praca=request.praca,
            filters=request.filters,
            programas=[],
            faixas_horarias=[],
            program_charts=[],
        )

    g_ref = apply_grade_filters(
        df_g=df_grades,
        praca=request.praca,
        start_date=pd.to_datetime(
            request.filters.ref_start
        ).date(),
        end_date=pd.to_datetime(
            request.filters.ref_end
        ).date(),
        dow_idx=request.filters.dow_idx,
        min_start=DIARIO_START_MIN,
        min_end=DIARIO_END_MIN,
    )

    g_comp = apply_grade_filters(
        df_g=df_grades,
        praca=request.praca,
        start_date=pd.to_datetime(
            request.filters.comp_start
        ).date(),
        end_date=pd.to_datetime(
            request.filters.comp_end
        ).date(),
        dow_idx=request.filters.dow_idx,
        min_start=DIARIO_START_MIN,
        min_end=DIARIO_END_MIN,
    )

    g_ref = _with_program_key(
        _remove_programas_madrugada_diario(g_ref)
    )
    g_comp = _with_program_key(
        _remove_programas_madrugada_diario(g_comp)
    )

    programas_rows: list[DiarioProgramRow] = []

    if not g_ref.empty:
        # A lista vem somente da referência.
        reference_program_keys = (
            g_ref["_program_key"]
            .dropna()
            .astype(str)
            .drop_duplicates()
            .tolist()
        )

        for program_key in reference_program_keys:
            g_ref_program = g_ref[
                g_ref["_program_key"] == program_key
            ].copy()

            display_name = _reference_display_name(
                g_ref_program
            )
            occ_ref = _consolidate_occurrences(
                g_ref_program
            )

            if not display_name or occ_ref.empty:
                continue

            avg_window = avg_window_from_grade(occ_ref)

            if not avg_window:
                continue

            start_min, end_min = map(int, avg_window)

            if end_min < start_min:
                start_min, end_min = end_min, start_min

            if start_min < DIARIO_START_MIN:
                continue

            # O comparativo apenas procura a mesma chave da referência.
            # Programas exclusivos do comparativo nunca entram neste loop.
            g_comp_program = g_comp[
                g_comp["_program_key"] == program_key
            ].copy()
            occ_comp = _consolidate_occurrences(
                g_comp_program
            )

            ref_value, details_ref = _program_mean_by_occurrences(
                df_ref,
                occ_ref,
            )
            comp_value, details_comp = _program_mean_by_occurrences(
                df_comp,
                occ_comp,
            )

            delta_abs = (
                ref_value - comp_value
                if pd.notna(ref_value) and pd.notna(comp_value)
                else np.nan
            )

            programas_rows.append(
                DiarioProgramRow(
                    programa=display_name,
                    hora_inicio=min_to_hhmm(start_min),
                    hora_fim=min_to_hhmm(end_min),
                    start_min=start_min,
                    end_min=end_min,
                    ref_value=clean_float(ref_value),
                    comp_value=clean_float(comp_value),
                    delta_abs=clean_float(delta_abs),
                    delta_pct=clean_float(
                        safe_pct(delta_abs, comp_value)
                    ),
                    qtd_dias_ref=(
                        int(details_ref["date"].nunique())
                        if not details_ref.empty
                        else 0
                    ),
                    qtd_dias_comp=(
                        int(details_comp["date"].nunique())
                        if not details_comp.empty
                        else 0
                    ),
                )
            )

    programas_rows = sorted(
        programas_rows,
        key=lambda item: (
            item.start_min,
            item.end_min,
            item.programa,
        ),
    )

    program_charts = _build_program_charts(
        request=request,
        g_ref=g_ref,
        g_comp=g_comp,
        df_ref=df_ref,
        df_comp=df_comp,
    )

    faixas_horarias = [
        _build_daypart_row(
            "Matutino",
            "06:00–12:00",
            6 * 60,
            12 * 60,
            df_ref,
            df_comp,
        ),
        _build_daypart_row(
            "Vespertino",
            "12:00–18:00",
            12 * 60,
            18 * 60,
            df_ref,
            df_comp,
        ),
        _build_daypart_row(
            "Noturno",
            "18:00–23:59",
            18 * 60,
            DIARIO_END_MIN,
            df_ref,
            df_comp,
        ),
        _build_daypart_row(
            "Dia operacional",
            "04:00–23:59",
            DIARIO_START_MIN,
            DIARIO_END_MIN,
            df_ref,
            df_comp,
        ),
    ]

    return DiarioResponse(
        success=True,
        message=(
            "Diário calculado com programas definidos "
            "exclusivamente pela referência."
        ),
        praca=request.praca,
        filters=request.filters,
        programas=programas_rows,
        faixas_horarias=faixas_horarias,
        program_charts=program_charts,
    )
