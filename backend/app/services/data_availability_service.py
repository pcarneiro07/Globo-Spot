# backend/app/services/data_availability_service.py

from __future__ import annotations

from datetime import date
from typing import Iterable, Optional

import pandas as pd

from app.core.config import get_settings
from app.core.constants import PRACAS_FIXAS
from app.core.schemas import DataAvailabilityItem, DataAvailabilityResponse
from app.repositories.factory import get_repository
from app.repositories.synapse_connection import query_df
from app.services.masters_service import get_masters_status


DATASET_ORDER = {
    "TVs Únicas": 0,
    "TVs Totais": 1,
    "Grade": 2,
}

PRACA_ORDER = {praca: index for index, praca in enumerate(PRACAS_FIXAS)}


def _qident(value: str) -> str:
    return "[" + str(value).replace("]", "]]") + "]"


def _table(schema: str, table: str) -> str:
    return f"{_qident(schema)}.{_qident(table)}"


def _date_expr(column_sql: str) -> str:
    return f"""
    COALESCE(
        TRY_CONVERT(date, {column_sql}, 23),
        TRY_CONVERT(date, {column_sql}, 103),
        TRY_CONVERT(date, {column_sql}, 112),
        TRY_CONVERT(date, {column_sql})
    )
    """


def _date_from_ymd_expr(year_sql: str, month_sql: str, day_sql: str) -> str:
    year_value = f"TRY_CAST({year_sql} AS INT)"
    month_value = f"TRY_CAST({month_sql} AS INT)"
    day_value = f"TRY_CAST({day_sql} AS INT)"

    return f"""
    CASE
        WHEN {year_value} BETWEEN 1900 AND 2100
         AND {month_value} BETWEEN 1 AND 12
         AND {day_value} BETWEEN 1 AND 31
            THEN DATEFROMPARTS({year_value}, {month_value}, {day_value})
        ELSE NULL
    END
    """


def _number_expr(column_sql: str) -> str:
    text_value = f"LTRIM(RTRIM(CAST({column_sql} AS VARCHAR(100))))"

    return f"""
    CASE
        WHEN {text_value} IS NULL OR {text_value} = '' THEN NULL
        WHEN {text_value} LIKE '%,%'
            THEN TRY_CAST(
                REPLACE(REPLACE({text_value}, '.', ''), ',', '.')
                AS FLOAT
            )
        ELSE TRY_CAST({text_value} AS FLOAT)
    END
    """


def _time_min_expr(column_sql: str) -> str:
    text_value = f"LTRIM(RTRIM(CAST({column_sql} AS VARCHAR(50))))"
    decimal_value = f"REPLACE({text_value}, ',', '.')"
    parsed_time = f"TRY_CONVERT(time(0), {text_value})"
    parsed_number = f"TRY_CAST({decimal_value} AS FLOAT)"

    return f"""
    CASE
        WHEN {text_value} IS NULL
          OR {text_value} = ''
          OR {text_value} IN ('-', '–', '—')
            THEN NULL

        WHEN {parsed_time} IS NOT NULL
            THEN DATEPART(HOUR, {parsed_time}) * 60
               + DATEPART(MINUTE, {parsed_time})

        WHEN {parsed_number} IS NOT NULL
         AND {parsed_number} >= 0
         AND {parsed_number} <= 2
            THEN CAST(ROUND({parsed_number} * 24 * 60, 0) AS INT) % 1440

        WHEN {text_value} LIKE '[0-9][0-9][0-9]'
            THEN
                CASE
                    WHEN TRY_CAST(LEFT({text_value}, 1) AS INT) BETWEEN 0 AND 23
                     AND TRY_CAST(RIGHT({text_value}, 2) AS INT) BETWEEN 0 AND 59
                        THEN TRY_CAST(LEFT({text_value}, 1) AS INT) * 60
                           + TRY_CAST(RIGHT({text_value}, 2) AS INT)
                    ELSE NULL
                END

        WHEN {text_value} LIKE '[0-9][0-9][0-9][0-9]'
            THEN
                CASE
                    WHEN TRY_CAST(LEFT({text_value}, 2) AS INT) BETWEEN 0 AND 23
                     AND TRY_CAST(RIGHT({text_value}, 2) AS INT) BETWEEN 0 AND 59
                        THEN TRY_CAST(LEFT({text_value}, 2) AS INT) * 60
                           + TRY_CAST(RIGHT({text_value}, 2) AS INT)
                    ELSE NULL
                END

        ELSE NULL
    END
    """


def _praca_expr(column_sql: str) -> str:
    raw_value = f"LTRIM(RTRIM(CAST({column_sql} AS VARCHAR(255))))"
    normalized_value = f"LOWER({raw_value})"

    return f"""
    CASE
        WHEN {normalized_value} IN ('cps', 'campinas', 'eptv campinas')
          OR {normalized_value} LIKE '%campinas%'
            THEN 'Eptv Campinas'

        WHEN {normalized_value} IN (
                'sca',
                'central',
                'são carlos',
                'sao carlos',
                'eptv central'
             )
          OR {normalized_value} LIKE '%central%'
          OR {normalized_value} LIKE '%são carlos%'
          OR {normalized_value} LIKE '%sao carlos%'
            THEN 'Eptv Central'

        WHEN {normalized_value} IN (
                'rib',
                'ribeirao',
                'ribeirão',
                'eptv ribeirao',
                'eptv ribeirão'
             )
          OR {normalized_value} LIKE '%ribeir%'
            THEN 'Eptv Ribeirao'

        WHEN {normalized_value} IN (
                'var',
                'varginha',
                'sul de minas',
                'sul minas',
                'eptv sul de minas'
             )
          OR {normalized_value} LIKE '%varginha%'
          OR {normalized_value} LIKE '%sul%minas%'
          OR {normalized_value} LIKE '%minas%'
            THEN 'Eptv Sul De Minas'

        ELSE {raw_value}
    END
    """


def _safe_date(value) -> Optional[date]:
    parsed = pd.to_datetime(value, errors="coerce")

    if pd.isna(parsed):
        return None

    return parsed.date()


def _safe_int(value) -> Optional[int]:
    if value is None or pd.isna(value):
        return None

    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _minutes_to_label(start_min: Optional[int], end_min: Optional[int]) -> Optional[str]:
    if start_min is None or end_min is None:
        return None

    def format_minute(value: int) -> str:
        value = int(value) % 1440
        return f"{value // 60:02d}:{value % 60:02d}"

    return f"{format_minute(start_min)}–{format_minute(end_min)}"


def _error_items(
    data_type: str,
    source_tables: list[str],
    error: Exception,
) -> list[DataAvailabilityItem]:
    detail = str(error)

    return [
        DataAvailabilityItem(
            data_type=data_type,
            praca=praca,
            source_tables=source_tables,
            status="erro",
            error=detail,
        )
        for praca in PRACAS_FIXAS
    ]


def _rows_to_items(
    df: pd.DataFrame,
    data_type: str,
    source_tables: list[str],
) -> list[DataAvailabilityItem]:
    items_by_praca: dict[str, DataAvailabilityItem] = {}

    if df is not None and not df.empty:
        for _, row in df.iterrows():
            praca = str(row.get("praca") or "").strip()

            if praca not in PRACAS_FIXAS:
                continue

            start_min = _safe_int(row.get("last_day_start_min"))
            end_min = _safe_int(row.get("last_day_end_min"))
            rows_count = _safe_int(row.get("rows_count")) or 0
            distinct_days = _safe_int(row.get("distinct_days")) or 0
            first_available = _safe_date(row.get("first_available"))
            last_available = _safe_date(row.get("last_available"))

            items_by_praca[praca] = DataAvailabilityItem(
                data_type=data_type,
                praca=praca,
                source_tables=source_tables,
                rows=rows_count,
                distinct_days=distinct_days,
                first_available=first_available,
                last_available=last_available,
                last_day_start_min=start_min,
                last_day_end_min=end_min,
                last_day_coverage=_minutes_to_label(start_min, end_min),
                status="atualizado" if last_available else "sem_dados",
            )

    for praca in PRACAS_FIXAS:
        if praca not in items_by_praca:
            items_by_praca[praca] = DataAvailabilityItem(
                data_type=data_type,
                praca=praca,
                source_tables=source_tables,
                status="sem_dados",
            )

    return [items_by_praca[praca] for praca in PRACAS_FIXAS]


def _query_tvs_unicas_status(std_schema: str) -> list[DataAvailabilityItem]:
    current_table = _table(std_schema, "tvs_unicas")
    historical_table = _table(std_schema, "tvs_unicas_historico")

    sql = f"""
WITH src AS (
    SELECT
        {_date_expr(_qident("data"))} AS data_date,
        {_time_min_expr(_qident("hora"))} AS minute_of_day,
        {_praca_expr(_qident("emissora"))} AS praca,
        {_number_expr(_qident("qtd_dispositivo_unicos_spot_por_emissora"))} AS valor
    FROM {current_table}

    UNION ALL

    SELECT
        {_date_expr(_qident("data"))} AS data_date,
        {_time_min_expr(_qident("hora"))} AS minute_of_day,
        {_praca_expr(_qident("praca_identificada"))} AS praca,
        {_number_expr(_qident("qtd_dispositivo_unicos_spot_por_emissora"))} AS valor
    FROM {historical_table}
),
valid AS (
    SELECT
        data_date,
        minute_of_day,
        praca,
        valor
    FROM src
    WHERE data_date IS NOT NULL
      AND minute_of_day IS NOT NULL
      AND praca IS NOT NULL
      AND valor IS NOT NULL
),
dedup AS (
    SELECT
        data_date,
        minute_of_day,
        praca,
        AVG(valor) AS valor
    FROM valid
    GROUP BY
        data_date,
        minute_of_day,
        praca
),
summary AS (
    SELECT
        praca,
        COUNT(*) AS rows_count,
        COUNT(DISTINCT data_date) AS distinct_days,
        MIN(data_date) AS first_available,
        MAX(data_date) AS last_available
    FROM dedup
    GROUP BY praca
),
last_day_coverage AS (
    SELECT
        d.praca,
        MIN(d.minute_of_day) AS last_day_start_min,
        MAX(d.minute_of_day) AS last_day_end_min
    FROM dedup AS d
    INNER JOIN summary
        ON summary.praca = d.praca
       AND summary.last_available = d.data_date
    GROUP BY d.praca
)
SELECT
    summary.praca,
    summary.rows_count,
    summary.distinct_days,
    summary.first_available,
    summary.last_available,
    coverage.last_day_start_min,
    coverage.last_day_end_min
FROM summary
LEFT JOIN last_day_coverage AS coverage
    ON coverage.praca = summary.praca
ORDER BY summary.praca;
"""

    source_tables = [
        f"{std_schema}.tvs_unicas",
        f"{std_schema}.tvs_unicas_historico",
    ]

    try:
        return _rows_to_items(
            query_df(sql),
            data_type="TVs Únicas",
            source_tables=source_tables,
        )
    except Exception as error:
        return _error_items("TVs Únicas", source_tables, error)


def _query_tvs_totais_status(std_schema: str) -> list[DataAvailabilityItem]:
    current_table = _table(std_schema, "tvs_totais")
    historical_table = _table(std_schema, "tvs_totais_historico")

    current_date = f"""
    COALESCE(
        {_date_expr(_qident("dt_audiencia_kantar_date"))},
        {_date_expr(_qident("dt_audiencia_kantar_date_formated"))},
        {_date_from_ymd_expr(
            _qident("ano"),
            _qident("mes"),
            _qident("dia"),
        )}
    )
    """

    sql = f"""
WITH src AS (
    SELECT
        {current_date} AS data_date,
        {_praca_expr(_qident("emissora"))} AS praca,
        {_number_expr(_qident("devices_unicos"))} AS valor
    FROM {current_table}

    UNION ALL

    SELECT
        {_date_expr(_qident("data"))} AS data_date,
        {_praca_expr(_qident("praca"))} AS praca,
        {_number_expr(_qident("valor"))} AS valor
    FROM {historical_table}
),
valid AS (
    SELECT
        data_date,
        praca,
        valor
    FROM src
    WHERE data_date IS NOT NULL
      AND praca IS NOT NULL
      AND valor IS NOT NULL
),
dedup AS (
    SELECT
        data_date,
        praca,
        AVG(valor) AS valor
    FROM valid
    GROUP BY
        data_date,
        praca
)
SELECT
    praca,
    COUNT(*) AS rows_count,
    COUNT(DISTINCT data_date) AS distinct_days,
    MIN(data_date) AS first_available,
    MAX(data_date) AS last_available,
    CAST(NULL AS INT) AS last_day_start_min,
    CAST(NULL AS INT) AS last_day_end_min
FROM dedup
GROUP BY praca
ORDER BY praca;
"""

    source_tables = [
        f"{std_schema}.tvs_totais",
        f"{std_schema}.tvs_totais_historico",
    ]

    try:
        return _rows_to_items(
            query_df(sql),
            data_type="TVs Totais",
            source_tables=source_tables,
        )
    except Exception as error:
        return _error_items("TVs Totais", source_tables, error)


def _query_grades_status(std_schema: str) -> list[DataAvailabilityItem]:
    grades_table = _table(std_schema, "grades")

    sql = f"""
WITH expanded AS (
    SELECT
        {_date_expr("g." + _qident("DATA"))} AS data_date,
        grade_map.praca,
        LTRIM(RTRIM(CAST(g.{_qident("PROGRAMA")} AS VARCHAR(500)))) AS programa,
        grade_map.start_raw,
        grade_map.end_raw
    FROM {grades_table} AS g
    CROSS APPLY (
        VALUES
            (
                'Eptv Campinas',
                CAST(g.{_qident("CPS_INICIO")} AS VARCHAR(50)),
                CAST(g.{_qident("CPS_FINAL")} AS VARCHAR(50))
            ),
            (
                'Eptv Central',
                CAST(g.{_qident("SCA_INICIO")} AS VARCHAR(50)),
                CAST(g.{_qident("SCA_FINAL")} AS VARCHAR(50))
            ),
            (
                'Eptv Ribeirao',
                CAST(g.{_qident("RIB_INICIO")} AS VARCHAR(50)),
                CAST(g.{_qident("RIB_FINAL")} AS VARCHAR(50))
            ),
            (
                'Eptv Sul De Minas',
                CAST(g.{_qident("VAR_INICIO")} AS VARCHAR(50)),
                CAST(g.{_qident("VAR_FINAL")} AS VARCHAR(50))
            )
    ) AS grade_map(praca, start_raw, end_raw)
),
parsed AS (
    SELECT
        data_date,
        praca,
        programa,
        {_time_min_expr("start_raw")} AS raw_start_min,
        {_time_min_expr("end_raw")} AS raw_end_min
    FROM expanded
),
valid AS (
    SELECT
        data_date,
        praca,
        programa,
        CASE
            WHEN raw_end_min < raw_start_min THEN raw_end_min
            ELSE raw_start_min
        END AS start_min,
        CASE
            WHEN raw_end_min < raw_start_min THEN raw_start_min
            ELSE raw_end_min
        END AS end_min
    FROM parsed
    WHERE data_date IS NOT NULL
      AND programa IS NOT NULL
      AND programa <> ''
      AND raw_start_min IS NOT NULL
      AND raw_end_min IS NOT NULL
),
summary AS (
    SELECT
        praca,
        COUNT(*) AS rows_count,
        COUNT(DISTINCT data_date) AS distinct_days,
        MIN(data_date) AS first_available,
        MAX(data_date) AS last_available
    FROM valid
    GROUP BY praca
),
last_day_coverage AS (
    SELECT
        d.praca,
        MIN(d.start_min) AS last_day_start_min,
        MAX(d.end_min) AS last_day_end_min
    FROM valid AS d
    INNER JOIN summary
        ON summary.praca = d.praca
       AND summary.last_available = d.data_date
    GROUP BY d.praca
)
SELECT
    summary.praca,
    summary.rows_count,
    summary.distinct_days,
    summary.first_available,
    summary.last_available,
    coverage.last_day_start_min,
    coverage.last_day_end_min
FROM summary
LEFT JOIN last_day_coverage AS coverage
    ON coverage.praca = summary.praca
ORDER BY summary.praca;
"""

    source_tables = [f"{std_schema}.grades"]

    try:
        return _rows_to_items(
            query_df(sql),
            data_type="Grade",
            source_tables=source_tables,
        )
    except Exception as error:
        return _error_items("Grade", source_tables, error)


def _apply_lag_status(
    items: Iterable[DataAvailabilityItem],
) -> tuple[list[DataAvailabilityItem], dict[str, Optional[date]], Optional[date]]:
    normalized_items = list(items)
    reference_dates: dict[str, Optional[date]] = {}

    for data_type in DATASET_ORDER:
        available_dates = [
            item.last_available
            for item in normalized_items
            if item.data_type == data_type and item.last_available is not None
        ]
        reference_dates[data_type] = max(available_dates) if available_dates else None

    all_reference_dates = [
        value
        for value in reference_dates.values()
        if value is not None
    ]
    global_reference_date = max(all_reference_dates) if all_reference_dates else None

    for item in normalized_items:
        if item.status == "erro":
            continue

        if item.last_available is None:
            item.status = "sem_dados"
            item.days_lag = None
            continue

        dataset_reference = reference_dates.get(item.data_type)

        if dataset_reference is None:
            item.status = "sem_dados"
            item.days_lag = None
            continue

        item.days_lag = max((dataset_reference - item.last_available).days, 0)
        item.status = "atualizado" if item.days_lag == 0 else "defasado"

    normalized_items.sort(
        key=lambda item: (
            DATASET_ORDER.get(item.data_type, 99),
            PRACA_ORDER.get(item.praca, 99),
        )
    )

    return normalized_items, reference_dates, global_reference_date


def _get_synapse_data_availability() -> DataAvailabilityResponse:
    settings = get_settings()
    std_schema = settings.SYNAPSE_STD_SCHEMA or "std"

    items = [
        *_query_tvs_unicas_status(std_schema),
        *_query_tvs_totais_status(std_schema),
        *_query_grades_status(std_schema),
    ]

    items, reference_dates, global_reference_date = _apply_lag_status(items)
    error_count = sum(item.status == "erro" for item in items)

    return DataAvailabilityResponse(
        success=error_count == 0,
        message=(
            "Disponibilidade das bases carregada diretamente do Azure Synapse."
            if error_count == 0
            else f"Disponibilidade carregada com erro em {error_count} fonte(s)."
        ),
        backend="synapse",
        schema_name=std_schema,
        reference_date=global_reference_date,
        reference_dates=reference_dates,
        items=items,
    )


def _get_csv_data_availability() -> DataAvailabilityResponse:
    old_status = get_masters_status()
    items: list[DataAvailabilityItem] = []

    for item in old_status.spot:
        items.append(
            DataAvailabilityItem(
                data_type="TVs Únicas",
                praca=item.praca,
                source_tables=[item.file_name],
                rows=item.rows,
                distinct_days=0,
                first_available=_safe_date(item.first_available),
                last_available=_safe_date(item.last_available),
                status="atualizado" if item.exists and item.last_available else "sem_dados",
            )
        )

    for item in old_status.totais:
        items.append(
            DataAvailabilityItem(
                data_type="TVs Totais",
                praca=item.praca,
                source_tables=[item.file_name],
                rows=item.rows,
                distinct_days=0,
                first_available=_safe_date(item.first_available),
                last_available=_safe_date(item.last_available),
                status="atualizado" if item.exists and item.last_available else "sem_dados",
            )
        )

    try:
        repository = get_repository()
        grade_df = repository.get_grades_for_years([])

        for praca in PRACAS_FIXAS:
            praca_df = grade_df[grade_df["praca"] == praca].copy()

            if praca_df.empty:
                items.append(
                    DataAvailabilityItem(
                        data_type="Grade",
                        praca=praca,
                        source_tables=["data/grades"],
                        status="sem_dados",
                    )
                )
                continue

            dates = pd.to_datetime(praca_df["date"], errors="coerce")
            dates = dates.dropna()

            last_available = dates.max().date() if not dates.empty else None
            first_available = dates.min().date() if not dates.empty else None
            last_day_df = praca_df[
                pd.to_datetime(praca_df["date"], errors="coerce").dt.date
                == last_available
            ]

            start_min = _safe_int(last_day_df["start_min"].min()) if not last_day_df.empty else None
            end_min = _safe_int(last_day_df["end_min"].max()) if not last_day_df.empty else None

            items.append(
                DataAvailabilityItem(
                    data_type="Grade",
                    praca=praca,
                    source_tables=["data/grades"],
                    rows=int(len(praca_df)),
                    distinct_days=int(dates.dt.date.nunique()),
                    first_available=first_available,
                    last_available=last_available,
                    last_day_start_min=start_min,
                    last_day_end_min=end_min,
                    last_day_coverage=_minutes_to_label(start_min, end_min),
                    status="atualizado" if last_available else "sem_dados",
                )
            )
    except Exception as error:
        items.extend(_error_items("Grade", ["data/grades"], error))

    items, reference_dates, global_reference_date = _apply_lag_status(items)
    error_count = sum(item.status == "erro" for item in items)

    return DataAvailabilityResponse(
        success=error_count == 0,
        message=(
            "Disponibilidade das bases locais carregada."
            if error_count == 0
            else f"Disponibilidade local carregada com erro em {error_count} fonte(s)."
        ),
        backend="csv",
        schema_name=None,
        reference_date=global_reference_date,
        reference_dates=reference_dates,
        items=items,
    )


def get_data_availability_status() -> DataAvailabilityResponse:
    settings = get_settings()

    if settings.use_synapse:
        return _get_synapse_data_availability()

    return _get_csv_data_availability()
