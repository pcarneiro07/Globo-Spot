# backend/app/repositories/synapse_repository.py

from datetime import date
from typing import List, Optional, Tuple

import numpy as np
import pandas as pd

from app.core.config import get_settings
from app.core.constants import TVS_UNICAS_METRIC_COL
from app.repositories.synapse_connection import query_df


class SynapseRepository:
    """
    Repositório Synapse.

    Objetivo:
    - nunca carregar o banco inteiro;
    - sempre filtrar por praça/data/horário no SQL;
    - devolver DataFrames pequenos para os services.
    """

    source_name = "synapse"

    def __init__(self) -> None:
        self.settings = get_settings()
        self.std_schema = self.settings.SYNAPSE_STD_SCHEMA or "std"

    @staticmethod
    def _qident(value: str) -> str:
        return "[" + str(value).replace("]", "]]") + "]"

    def _table(self, schema: str, table: str) -> str:
        return f"{self._qident(schema)}.{self._qident(table)}"

    @staticmethod
    def _date_param(value: date) -> str:
        return pd.to_datetime(value).date().isoformat()

    @staticmethod
    def _number_expr(column_sql: str) -> str:
        txt = f"LTRIM(RTRIM(CAST({column_sql} AS VARCHAR(100))))"

        return f"""
        CASE
            WHEN {txt} LIKE '%,%'
                THEN TRY_CAST(REPLACE(REPLACE({txt}, '.', ''), ',', '.') AS FLOAT)
            ELSE TRY_CAST({txt} AS FLOAT)
        END
        """

    @staticmethod
    def _date_expr(column_sql: str) -> str:
        return f"""
        COALESCE(
            TRY_CONVERT(date, {column_sql}, 23),
            TRY_CONVERT(date, {column_sql}, 103),
            TRY_CONVERT(date, {column_sql})
        )
        """

    @staticmethod
    def _time_expr(column_sql: str) -> str:
        return f"TRY_CONVERT(time(0), {column_sql})"

    @staticmethod
    def _praca_expr(column_sql: str) -> str:
        txt = f"LOWER(LTRIM(RTRIM(CAST({column_sql} AS VARCHAR(255)))))"

        return f"""
        CASE
            WHEN {txt} LIKE '%campinas%' THEN 'Eptv Campinas'
            WHEN {txt} LIKE '%central%' THEN 'Eptv Central'
            WHEN {txt} LIKE '%ribeir%' THEN 'Eptv Ribeirao'
            WHEN {txt} LIKE '%minas%' THEN 'Eptv Sul De Minas'
            ELSE LTRIM(RTRIM(CAST({column_sql} AS VARCHAR(255))))
        END
        """

    def _tvs_unicas_base_cte(self) -> str:
        schema = self.std_schema

        tvs_unicas = self._table(schema, "tvs_unicas")
        tvs_unicas_historico = self._table(schema, "tvs_unicas_historico")

        metric_current = self._qident("qtd_dispositivo_unicos_spot_por_emissora")
        metric_hist = self._qident("qtd_dispositivo_unicos_spot_por_emissora")

        return f"""
WITH src AS (
    SELECT
        {self._date_expr(self._qident("data"))} AS data_date,
        {self._time_expr(self._qident("hora"))} AS hora_time,
        {self._praca_expr(self._qident("emissora"))} AS praca,
        {self._number_expr(metric_current)} AS valor
    FROM {tvs_unicas}

    UNION ALL

    SELECT
        {self._date_expr(self._qident("data"))} AS data_date,
        {self._time_expr(self._qident("hora"))} AS hora_time,
        {self._praca_expr(self._qident("praca_identificada"))} AS praca,
        {self._number_expr(metric_hist)} AS valor
    FROM {tvs_unicas_historico}
),
normalized AS (
    SELECT
        DATEADD(
            MINUTE,
            DATEPART(HOUR, hora_time) * 60 + DATEPART(MINUTE, hora_time),
            CAST(data_date AS datetime2)
        ) AS dt,
        data_date,
        DATEPART(HOUR, hora_time) * 60 + DATEPART(MINUTE, hora_time) AS minute_of_day,
        praca,
        valor
    FROM src
    WHERE data_date IS NOT NULL
      AND hora_time IS NOT NULL
      AND praca IS NOT NULL
      AND valor IS NOT NULL
),
dedup AS (
    SELECT
        dt,
        data_date,
        minute_of_day,
        praca,
        AVG(valor) AS valor
    FROM normalized
    GROUP BY
        dt,
        data_date,
        minute_of_day,
        praca
)
"""

    @staticmethod
    def _dow_sql_condition(
        dow_idx: Optional[List[int]],
        params: list,
        date_column: str = "data_date",
    ) -> str:
        clean = sorted(set(int(x) for x in (dow_idx or [])))

        if not clean:
            return ""

        placeholders = ", ".join(["?"] * len(clean))
        params.extend(clean)

        return f"""
      AND (DATEDIFF(DAY, CAST('19000101' AS date), {date_column}) % 7) IN ({placeholders})
"""

    def _filtered_tvs_unicas_cte(
        self,
        praca: str,
        start: date,
        end: date,
        dow_idx: Optional[List[int]],
        min_start: Optional[int],
        min_end: Optional[int],
        params: list,
    ) -> str:
        params.extend(
            [
                praca,
                self._date_param(start),
                self._date_param(end),
                int(0 if min_start is None else min_start),
                int((24 * 60 - 1) if min_end is None else min_end),
            ]
        )

        dow_condition = self._dow_sql_condition(
            dow_idx=dow_idx,
            params=params,
            date_column="data_date",
        )

        return f"""
{self._tvs_unicas_base_cte()},
filtered AS (
    SELECT
        dt,
        data_date,
        minute_of_day,
        praca,
        valor
    FROM dedup
    WHERE praca = ?
      AND data_date >= TRY_CONVERT(date, ?)
      AND data_date <= TRY_CONVERT(date, ?)
      AND minute_of_day >= ?
      AND minute_of_day <= ?
      {dow_condition}
)
"""

    def get_tvs_unicas_period(
        self,
        praca: str,
        start: date,
        end: date,
        dow_idx: Optional[List[int]] = None,
        min_start: Optional[int] = None,
        min_end: Optional[int] = None,
    ) -> pd.DataFrame:
        params: list = []

        sql = f"""
{self._filtered_tvs_unicas_cte(
    praca=praca,
    start=start,
    end=end,
    dow_idx=dow_idx,
    min_start=min_start,
    min_end=min_end,
    params=params,
)}
SELECT
    dt,
    praca AS [praça_identificada],
    valor AS [{TVS_UNICAS_METRIC_COL}]
FROM filtered
ORDER BY dt;
"""

        df = query_df(sql, params=params)

        if df is None or df.empty:
            return pd.DataFrame(
                columns=[
                    "dt",
                    "praça_identificada",
                    TVS_UNICAS_METRIC_COL,
                ]
            )

        df["dt"] = pd.to_datetime(df["dt"], errors="coerce").dt.floor("min")
        df[TVS_UNICAS_METRIC_COL] = pd.to_numeric(
            df[TVS_UNICAS_METRIC_COL],
            errors="coerce",
        )
        df["praça_identificada"] = df["praça_identificada"].astype(str)

        df = df.dropna(subset=["dt", "praça_identificada", TVS_UNICAS_METRIC_COL])

        return df[
            [
                "dt",
                "praça_identificada",
                TVS_UNICAS_METRIC_COL,
            ]
        ].copy()

    def get_tvs_unicas_curve_and_mean(
        self,
        praca: str,
        start: date,
        end: date,
        dow_idx: Optional[List[int]] = None,
        min_start: Optional[int] = None,
        min_end: Optional[int] = None,
    ) -> Tuple[float, pd.Series]:
        params: list = []

        sql = f"""
{self._filtered_tvs_unicas_cte(
    praca=praca,
    start=start,
    end=end,
    dow_idx=dow_idx,
    min_start=min_start,
    min_end=min_end,
    params=params,
)},
summary AS (
    SELECT
        AVG(valor) AS mean_value
    FROM filtered
),
curve AS (
    SELECT
        minute_of_day,
        AVG(valor) AS curve_value
    FROM filtered
    GROUP BY minute_of_day
)
SELECT
    curve.minute_of_day,
    curve.curve_value,
    summary.mean_value
FROM curve
CROSS JOIN summary
ORDER BY curve.minute_of_day;
"""

        df = query_df(sql, params=params)

        if df is None or df.empty:
            return np.nan, pd.Series(dtype=float)

        df["minute_of_day"] = pd.to_numeric(df["minute_of_day"], errors="coerce")
        df["curve_value"] = pd.to_numeric(df["curve_value"], errors="coerce")
        df["mean_value"] = pd.to_numeric(df["mean_value"], errors="coerce")

        df = df.dropna(subset=["minute_of_day", "curve_value"])

        if df.empty:
            return np.nan, pd.Series(dtype=float)

        mean_value = (
            float(df["mean_value"].dropna().iloc[0])
            if df["mean_value"].notna().any()
            else np.nan
        )

        curve = (
            df.set_index("minute_of_day")["curve_value"]
            .sort_index()
            .astype(float)
        )

        curve.index = curve.index.astype(int)

        return mean_value, curve

# BEGIN GLOBOSPOT SYNAPSE EXTENSIONS - TVS TOTAIS + GRADES

def _synapse_date_from_ymd_expr(year_sql: str, month_sql: str, day_sql: str) -> str:
    y = f"TRY_CAST({year_sql} AS INT)"
    m = f"TRY_CAST({month_sql} AS INT)"
    d = f"TRY_CAST({day_sql} AS INT)"

    return f"""
    CASE
        WHEN {y} BETWEEN 1900 AND 2100
         AND {m} BETWEEN 1 AND 12
         AND {d} BETWEEN 1 AND 31
            THEN DATEFROMPARTS({y}, {m}, {d})
        ELSE NULL
    END
    """


def _synapse_time_min_expr(column_sql: str) -> str:
    txt = f"LTRIM(RTRIM(CAST({column_sql} AS VARCHAR(50))))"
    txt_dot = f"REPLACE({txt}, ',', '.')"
    t = f"TRY_CONVERT(time(0), {txt})"
    n = f"TRY_CAST({txt_dot} AS FLOAT)"

    return f"""
    CASE
        WHEN {txt} IS NULL OR {txt} = '' OR {txt} IN ('-', '–', '—') THEN NULL

        WHEN {t} IS NOT NULL
            THEN DATEPART(HOUR, {t}) * 60 + DATEPART(MINUTE, {t})

        WHEN {n} IS NOT NULL AND {n} >= 0 AND {n} <= 2
            THEN CAST(ROUND({n} * 24 * 60, 0) AS INT) % 1440

        WHEN {txt} LIKE '[0-9][0-9][0-9]'
            THEN
                CASE
                    WHEN TRY_CAST(LEFT({txt}, 1) AS INT) BETWEEN 0 AND 23
                     AND TRY_CAST(RIGHT({txt}, 2) AS INT) BETWEEN 0 AND 59
                        THEN TRY_CAST(LEFT({txt}, 1) AS INT) * 60 + TRY_CAST(RIGHT({txt}, 2) AS INT)
                    ELSE NULL
                END

        WHEN {txt} LIKE '[0-9][0-9][0-9][0-9]'
            THEN
                CASE
                    WHEN TRY_CAST(LEFT({txt}, 2) AS INT) BETWEEN 0 AND 23
                     AND TRY_CAST(RIGHT({txt}, 2) AS INT) BETWEEN 0 AND 59
                        THEN TRY_CAST(LEFT({txt}, 2) AS INT) * 60 + TRY_CAST(RIGHT({txt}, 2) AS INT)
                    ELSE NULL
                END

        ELSE NULL
    END
    """


def _synapse_tvs_totais_base_cte(self) -> str:
    schema = self.std_schema

    tvs_totais = self._table(schema, "tvs_totais")
    tvs_totais_historico = self._table(schema, "tvs_totais_historico")

    data_current = f"""
    COALESCE(
        {self._date_expr(self._qident("dt_audiencia_kantar_date"))},
        {_synapse_date_from_ymd_expr(self._qident("ano"), self._qident("mes"), self._qident("dia"))}
    )
    """

    return f"""
WITH src AS (
    SELECT
        {data_current} AS data_date,
        {self._praca_expr(self._qident("emissora"))} AS praca,
        {self._number_expr(self._qident("devices_unicos"))} AS valor
    FROM {tvs_totais}

    UNION ALL

    SELECT
        {self._date_expr(self._qident("data"))} AS data_date,
        {self._praca_expr(self._qident("praca"))} AS praca,
        {self._number_expr(self._qident("valor"))} AS valor
    FROM {tvs_totais_historico}
),
normalized AS (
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
    FROM normalized
    GROUP BY
        data_date,
        praca
)
"""


def _synapse_get_tvs_totais_praca(self, praca, start=None, end=None):
    params = [praca]
    date_filter = ""

    if start is not None:
        date_filter += " AND data_date >= TRY_CONVERT(date, ?)\n"
        params.append(self._date_param(start))

    if end is not None:
        date_filter += " AND data_date <= TRY_CONVERT(date, ?)\n"
        params.append(self._date_param(end))

    sql = f"""
{_synapse_tvs_totais_base_cte(self)}
SELECT
    data_date AS [Data],
    praca AS [Praça],
    valor AS [Valor]
FROM dedup
WHERE praca = ?
{date_filter}
ORDER BY data_date;
"""

    df = query_df(sql, params=params)

    if df is None or df.empty:
        return pd.DataFrame(columns=["Data", "Praça", "Valor"])

    df["Data"] = pd.to_datetime(df["Data"], errors="coerce").dt.date
    df["Praça"] = df["Praça"].astype(str)
    df["Valor"] = pd.to_numeric(df["Valor"], errors="coerce")

    df = df.dropna(subset=["Data", "Praça", "Valor"])

    return df[["Data", "Praça", "Valor"]].copy()


def _synapse_get_grades_for_years(self, years_try):
    schema = self.std_schema
    grades = self._table(schema, "grades")

    data_col = self._qident("DATA")
    programa_col = self._qident("PROGRAMA")

    pairs = [
        ("Eptv Campinas", "CPS_INICIO", "CPS_FINAL"),
        ("Eptv Ribeirao", "RIB_INICIO", "RIB_FINAL"),
        ("Eptv Central", "SCA_INICIO", "SCA_FINAL"),
        ("Eptv Sul De Minas", "VAR_INICIO", "VAR_FINAL"),
    ]

    union_parts = []

    for praca, ini_col, fim_col in pairs:
        union_parts.append(
            f"""
SELECT
    {self._date_expr(data_col)} AS data_date,
    '{praca}' AS praca,
    LTRIM(RTRIM(CAST({programa_col} AS VARCHAR(500)))) AS programa,
    {_synapse_time_min_expr(self._qident(ini_col))} AS raw_start_min,
    {_synapse_time_min_expr(self._qident(fim_col))} AS raw_end_min
FROM {grades}
"""
        )

    union_sql = "\nUNION ALL\n".join(part.strip() for part in union_parts)

    params = []
    year_filter = ""

    clean_years = sorted(set(int(y) for y in (years_try or []) if y))

    if clean_years:
        placeholders = ", ".join(["?"] * len(clean_years))
        params.extend(clean_years)
        year_filter = f" AND YEAR(data_date) IN ({placeholders})\n"

    sql = f"""
WITH src AS (
{union_sql}
),
normalized AS (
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
    FROM src
    WHERE data_date IS NOT NULL
      AND programa IS NOT NULL
      AND programa <> ''
      AND raw_start_min IS NOT NULL
      AND raw_end_min IS NOT NULL
      {year_filter}
)
SELECT
    DAY(data_date) AS [day],
    MONTH(data_date) AS [month],
    YEAR(data_date) AS [year],
    praca,
    programa,
    start_min,
    end_min,
    'synapse.std.grades' AS [file],
    data_date AS [date]
FROM normalized
ORDER BY
    data_date,
    praca,
    start_min,
    end_min,
    programa;
"""

    df = query_df(sql, params=params)

    columns = [
        "day",
        "month",
        "year",
        "praca",
        "programa",
        "start_min",
        "end_min",
        "file",
        "date",
    ]

    if df is None or df.empty:
        return pd.DataFrame(columns=columns)

    df["day"] = pd.to_numeric(df["day"], errors="coerce")
    df["month"] = pd.to_numeric(df["month"], errors="coerce")
    df["year"] = pd.to_numeric(df["year"], errors="coerce")
    df["start_min"] = pd.to_numeric(df["start_min"], errors="coerce")
    df["end_min"] = pd.to_numeric(df["end_min"], errors="coerce")
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date

    df = df.dropna(
        subset=[
            "day",
            "month",
            "year",
            "praca",
            "programa",
            "start_min",
            "end_min",
            "date",
        ]
    )

    df["day"] = df["day"].astype(int)
    df["month"] = df["month"].astype(int)
    df["year"] = df["year"].astype(int)
    df["start_min"] = df["start_min"].astype(int)
    df["end_min"] = df["end_min"].astype(int)
    df["programa"] = df["programa"].astype(str).str.strip()
    df["praca"] = df["praca"].astype(str)

    return df[columns].copy()


SynapseRepository._date_from_ymd_expr = staticmethod(_synapse_date_from_ymd_expr)
SynapseRepository._time_min_expr = staticmethod(_synapse_time_min_expr)
SynapseRepository._tvs_totais_base_cte = _synapse_tvs_totais_base_cte
SynapseRepository.get_tvs_totais_praca = _synapse_get_tvs_totais_praca
SynapseRepository.get_grades_for_years = _synapse_get_grades_for_years

# END GLOBOSPOT SYNAPSE EXTENSIONS - TVS TOTAIS + GRADES
