# backend/app/core/constants.py

import re
from pathlib import Path
from typing import Dict, List, Pattern, Tuple


# ============================================================
# PRAÇAS
# ============================================================

PRACAS_FIXAS: List[str] = [
    "Eptv Campinas",
    "Eptv Central",
    "Eptv Ribeirao",
    "Eptv Sul De Minas",
]


PRACA_PATTERNS: List[Tuple[Pattern[str], str]] = [
    (re.compile(r"campinas", re.IGNORECASE), "Eptv Campinas"),
    (re.compile(r"central", re.IGNORECASE), "Eptv Central"),
    (re.compile(r"ribeirao|ribeir[aã]o", re.IGNORECASE), "Eptv Ribeirao"),
    (re.compile(r"sul\s*de\s*minas|minas", re.IGNORECASE), "Eptv Sul De Minas"),
]


PRACA_SHORT_NAMES: Dict[str, str] = {
    "Eptv Campinas": "Campinas",
    "Eptv Central": "Central",
    "Eptv Ribeirao": "Ribeirao",
    "Eptv Sul De Minas": "Sul De Minas",
}


PRACA_DISPLAY_NAMES: Dict[str, str] = {
    "Eptv Campinas": "Campinas",
    "Eptv Central": "Central",
    "Eptv Ribeirao": "Ribeirão Preto",
    "Eptv Sul De Minas": "Sul de Minas",
}


PRACA_SLUGS: Dict[str, str] = {
    "Eptv Campinas": "campinas",
    "Eptv Central": "central",
    "Eptv Ribeirao": "ribeirao",
    "Eptv Sul De Minas": "sul-de-minas",
}


SLUG_TO_PRACA: Dict[str, str] = {v: k for k, v in PRACA_SLUGS.items()}


# ============================================================
# COLUNAS / DATAS
# ============================================================

DT_CANDIDATES: List[str] = [
    "dt",
    "data_hora",
    "datahora",
    "datetime",
    "date_time",
    "timestamp",
    "time_stamp",
    "datahora_spot",
    "data_hora_spot",
    "data",
    "date",
]


TVS_UNICAS_METRIC_COL: str = "qt_unique_devices_spot_por_emissora"

TVS_UNICAS_OUTPUT_COLUMNS: List[str] = [
    "dt",
    "praça_identificada",
    TVS_UNICAS_METRIC_COL,
]

TVS_TOTAIS_OUTPUT_COLUMNS: List[str] = [
    "Data",
    "Praça",
    "Valor",
]


DOW_LABEL_TO_IDX: Dict[str, int] = {
    "Seg": 0,
    "Ter": 1,
    "Qua": 2,
    "Qui": 3,
    "Sex": 4,
    "Sáb": 5,
    "Sab": 5,
    "Dom": 6,
}

DOW_IDX_TO_LABEL: Dict[int, str] = {
    0: "Seg",
    1: "Ter",
    2: "Qua",
    3: "Qui",
    4: "Sex",
    5: "Sáb",
    6: "Dom",
}


PT_MONTH: Dict[str, int] = {
    "jan": 1,
    "fev": 2,
    "mar": 3,
    "abr": 4,
    "mai": 5,
    "jun": 6,
    "jul": 7,
    "ago": 8,
    "set": 9,
    "out": 10,
    "nov": 11,
    "dez": 12,
}


# ============================================================
# ARQUIVOS MESTRES LEGADOS
# ============================================================

def spot_master_filename(praca: str, data_dir: Path) -> Path:
    """
    Mantém o padrão legado atual:
    Spot Eptv {short} Diretoria.csv
    """
    short = praca.replace("Eptv ", "").strip()
    return Path(data_dir) / f"Spot Eptv {short} Diretoria.csv"


def totais_master_filename(praca: str, data_dir: Path) -> Path:
    """
    Mantém os nomes legados atuais dos CSVs de TVs Totais.
    """
    data_dir = Path(data_dir)

    if praca == "Eptv Campinas":
        return data_dir / "TVs Totais Campinas.csv"

    if praca == "Eptv Central":
        return data_dir / "TVs Totais Central.csv"

    if praca == "Eptv Ribeirao":
        return data_dir / "TVs Totais Ribeirão.csv"

    if praca == "Eptv Sul De Minas":
        return data_dir / "TVs Totais Sul de Minas.csv"

    short = praca.replace("Eptv ", "").strip()
    return data_dir / f"TVs Totais {short}.csv"


# ============================================================
# CORES
# ============================================================

COLOR_CUR: str = "#1f77b4"
COLOR_PREV: str = "#ff7f0e"

CHART_REF_COLOR: str = "#0010FF"
CHART_COMP_COLOR: str = "#8a8a8a"

POSITIVE_COLOR: str = "#1DB954"
NEGATIVE_COLOR: str = "#FF4D4D"


# ============================================================
# GRADES
# ============================================================

PRACA_COL_MAP: Dict[str, str] = {
    "CPS": "Eptv Campinas",
    "RIB": "Eptv Ribeirao",
    "SCA": "Eptv Central",
    "VAR": "Eptv Sul De Minas",
}


GRADE_REQUIRED_PROGRAM_COL: str = "PROGRAMA"


# ============================================================
# EVENTOS 16QAM
# ============================================================

EVENTO_16QAM = {
    "campinas": "2025-05-20",
    "central": "2025-11-17",
    "ribeirao": "2025-12-02",
    "sul-de-minas": "2025-10-13",
}


# ============================================================
# CONFIGURAÇÃO DE FAIXAS HORÁRIAS
# Mantida do sistema legado.
# ============================================================

FAIXAS_CONFIG = {
    "Ribeirao": {
        "weekday": [
            {"ini": "07:30", "fim": "08:30", "cor": "#FFF2B2"},
            {"ini": "11:45", "fim": "13:00", "cor": "#FFCC80"},
            {"ini": "13:00", "fim": "13:23", "cor": "#FB8C00"},
            {"ini": "19:05", "fim": "19:40", "cor": "#90CAF9"},
        ],
        "sabado": [
            {"ini": "09:15", "fim": "09:45", "cor": "#2E7D32"},
            {"ini": "11:53", "fim": "12:59", "cor": "#FFCC80"},
            {"ini": "12:59", "fim": "13:24", "cor": "#FB8C00"},
            {"ini": "14:37", "fim": "15:19", "cor": "#0D47A1"},
            {"ini": "15:20", "fim": "15:47", "cor": "#80DEEA"},
            {"ini": "15:47", "fim": "16:12", "cor": "#D79156"},
            {"ini": "19:30", "fim": "19:51", "cor": "#90CAF9"},
        ],
        "domingo": [
            {"ini": "07:34", "fim": "08:02", "cor": "#1565C0"}
        ],
        "cards_weekday": [
            {"ini": "07:30", "fim": "08:30", "label": "07:30–08:30", "prog": "Bom Dia Cidade"},
            {"ini": "11:45", "fim": "13:00", "label": "11:45–13:00", "prog": "EPTV1"},
            {"ini": "13:00", "fim": "13:23", "label": "13:00–13:23", "prog": "Globo Esporte"},
            {"ini": "19:05", "fim": "19:40", "label": "19:05–19:40", "prog": "EPTV2"},
        ],
        "cards_sabado": [
            {"ini": "09:15", "fim": "09:45", "label": "09:15–09:45", "prog": "EP Agro"},
            {"ini": "11:53", "fim": "12:59", "label": "11:53–12:59", "prog": "EPTV1"},
            {"ini": "12:59", "fim": "13:24", "label": "12:59–13:24", "prog": "Globo Esporte"},
            {"ini": "14:37", "fim": "15:19", "label": "14:37–15:19", "prog": "Terra da Gente"},
            {"ini": "15:20", "fim": "15:47", "label": "15:20–15:47", "prog": "Mais Caminhos"},
            {"ini": "15:47", "fim": "16:12", "label": "15:47–16:12", "prog": "EP na Rua"},
            {"ini": "19:30", "fim": "19:51", "label": "19:30–19:51", "prog": "EPTV 2"},
        ],
        "cards_domingo": [
            {"ini": "07:34", "fim": "08:02", "label": "06:38–07:05", "prog": "Espia Só"},
        ],
    },

    "Central": {
        "weekday": [
            {"ini": "07:30", "fim": "08:30", "cor": "#FFF2B2"},
            {"ini": "11:45", "fim": "13:00", "cor": "#FFCC80"},
            {"ini": "13:00", "fim": "13:23", "cor": "#FB8C00"},
            {"ini": "19:05", "fim": "19:40", "cor": "#90CAF9"},
        ],
        "sabado": [
            {"ini": "09:15", "fim": "09:45", "cor": "#2E7D32"},
            {"ini": "11:53", "fim": "12:59", "cor": "#FFCC80"},
            {"ini": "12:59", "fim": "13:24", "cor": "#FB8C00"},
            {"ini": "14:37", "fim": "15:19", "cor": "#0D47A1"},
            {"ini": "15:20", "fim": "15:47", "cor": "#80DEEA"},
            {"ini": "15:47", "fim": "16:12", "cor": "#D79156"},
            {"ini": "19:30", "fim": "19:51", "cor": "#90CAF9"},
        ],
        "domingo": [
            {"ini": "07:34", "fim": "08:02", "cor": "#1565C0"}
        ],
        "cards_weekday": [
            {"ini": "07:30", "fim": "08:30", "label": "07:30–08:30", "prog": "Bom Dia Cidade"},
            {"ini": "11:45", "fim": "13:00", "label": "11:45–13:00", "prog": "EPTV1"},
            {"ini": "13:00", "fim": "13:23", "label": "13:00–13:23", "prog": "Globo Esporte"},
            {"ini": "19:05", "fim": "19:40", "label": "19:05–19:40", "prog": "EPTV2"},
        ],
        "cards_sabado": [
            {"ini": "09:15", "fim": "09:45", "label": "09:15–09:45", "prog": "EP Agro"},
            {"ini": "11:53", "fim": "12:59", "label": "11:53–12:59", "prog": "EPTV1"},
            {"ini": "12:59", "fim": "13:24", "label": "12:59–13:24", "prog": "Globo Esporte"},
            {"ini": "14:37", "fim": "15:19", "label": "14:37–15:19", "prog": "Terra da Gente"},
            {"ini": "15:20", "fim": "15:47", "label": "15:20–15:47", "prog": "Mais Caminhos"},
            {"ini": "15:47", "fim": "16:12", "label": "15:47–16:12", "prog": "EP na Rua"},
            {"ini": "19:30", "fim": "19:51", "label": "19:30–19:51", "prog": "EPTV2"},
        ],
        "cards_domingo": [
            {"ini": "07:34", "fim": "08:02", "label": "07:34–08:02", "prog": "Espia Só"},
        ],
    },

    "Sul De Minas": {
        "weekday": [
            {"ini": "08:00", "fim": "08:30", "cor": "#FFF2B2"},
            {"ini": "11:45", "fim": "13:00", "cor": "#FFCC80"},
            {"ini": "19:05", "fim": "19:40", "cor": "#90CAF9"},
        ],
        "sabado": [
            {"ini": "09:15", "fim": "09:45", "cor": "#2E7D32"},
            {"ini": "11:53", "fim": "12:21", "cor": "#1565C0"},
            {"ini": "12:22", "fim": "13:02", "cor": "#FFCC80"},
            {"ini": "14:37", "fim": "15:18", "cor": "#0D47A1"},
            {"ini": "15:18", "fim": "15:47", "cor": "#80DEEA"},
            {"ini": "15:47", "fim": "16:12", "cor": "#D79156"},
            {"ini": "19:30", "fim": "19:51", "cor": "#90CAF9"},
        ],
        "domingo": [],
        "cards_weekday": [
            {"ini": "08:00", "fim": "08:30", "label": "08:00–08:30", "prog": "Bom Dia Cidade"},
            {"ini": "11:45", "fim": "13:00", "label": "11:45–13:00", "prog": "EPTV1"},
            {"ini": "19:05", "fim": "19:40", "label": "19:05–19:40", "prog": "EPTV2"},
        ],
        "cards_sabado": [
            {"ini": "09:15", "fim": "09:45", "label": "08:30–09:00", "prog": "EP Agro"},
            {"ini": "11:53", "fim": "12:21", "label": "11:53–12:21", "prog": "Espia Só"},
            {"ini": "12:21", "fim": "13:02", "label": "12:24–13:02", "prog": "EPTV1"},
            {"ini": "14:37", "fim": "15:18", "label": "14:37–15:18", "prog": "Terra da Gente"},
            {"ini": "15:18", "fim": "15:47", "label": "15:18–15:47", "prog": "Mais Caminhos"},
            {"ini": "15:47", "fim": "16:12", "label": "15:47–16:12", "prog": "EP na Rua"},
            {"ini": "19:30", "fim": "19:51", "label": "19:30–19:51", "prog": "EPTV2"},
        ],
        "cards_domingo": [],
    },

    "Campinas": {
        "weekday": [
            {"ini": "07:30", "fim": "08:30", "cor": "#FFF2B2"},
            {"ini": "11:45", "fim": "13:00", "cor": "#FFCC80"},
            {"ini": "13:00", "fim": "13:23", "cor": "#FB8C00"},
            {"ini": "19:05", "fim": "19:40", "cor": "#90CAF9"},
        ],
        "sabado": [
            {"ini": "08:31", "fim": "09:00", "cor": "#2E7D32"},
            {"ini": "11:46", "fim": "13:00", "cor": "#FFCC80"},
            {"ini": "13:00", "fim": "13:25", "cor": "#FB8C00"},
            {"ini": "14:39", "fim": "15:33", "cor": "#0D47A1"},
            {"ini": "15:33", "fim": "16:14", "cor": "#80DEEA"},
            {"ini": "19:22", "fim": "19:44", "cor": "#90CAF9"},
        ],
        "domingo": [
            {"ini": "07:34", "fim": "08:02", "cor": "#1565C0"}
        ],
        "cards_weekday": [
            {"ini": "07:30", "fim": "08:30", "label": "07:30–08:30", "prog": "Bom Dia Cidade"},
            {"ini": "11:45", "fim": "13:00", "label": "11:45–13:00", "prog": "EPTV1"},
            {"ini": "13:00", "fim": "13:23", "label": "13:00–13:23", "prog": "Globo Esporte"},
            {"ini": "19:05", "fim": "19:40", "label": "19:05–19:40", "prog": "EPTV2"},
        ],
        "cards_sabado": [
            {"ini": "08:31", "fim": "09:00", "label": "08:31–09:00", "prog": "EP Agro"},
            {"ini": "11:46", "fim": "13:00", "label": "11:46–13:00", "prog": "EPTV1"},
            {"ini": "13:00", "fim": "13:25", "label": "13:00–13:25", "prog": "Globo Esporte"},
            {"ini": "14:39", "fim": "15:33", "label": "14:39–15:33", "prog": "Terra da Gente"},
            {"ini": "15:33", "fim": "16:14", "label": "15:33–16:14", "prog": "Mais Caminhos"},
            {"ini": "19:22", "fim": "19:44", "label": "19:22–19:44", "prog": "EPTV2"},
        ],
        "cards_domingo": [
            {"ini": "07:34", "fim": "08:02", "label": "07:34–08:02", "prog": "Espia Só"},
        ],
    },
}
