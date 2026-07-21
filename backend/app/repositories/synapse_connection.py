# backend/app/repositories/synapse_connection.py

import os
from pathlib import Path
from typing import Any, Optional, Sequence

import jaydebeapi
import pandas as pd
from azure.identity import ClientSecretCredential

from app.core.config import get_settings


def _quote_jdbc_value(value: str) -> str:
    """
    Sanitização simples para valores de connection string JDBC.

    Aqui não montamos SQL; apenas propriedades da conexão.
    """
    return str(value).replace(";", "")


def _ensure_java_home() -> None:
    """
    Configura JAVA_HOME/PATH a partir do .env, se informado.

    Isso permite usar Java portátil sem instalar nada como admin.
    """
    settings = get_settings()
    java_home = settings.resolved_synapse_java_home

    if java_home is None:
        return

    if not java_home.exists():
        raise RuntimeError(f"SYNAPSE_JAVA_HOME não encontrado: {java_home}")

    java_bin = java_home / "bin"

    if not java_bin.exists():
        raise RuntimeError(f"Pasta bin do Java não encontrada: {java_bin}")

    os.environ["JAVA_HOME"] = str(java_home)

    current_path = os.environ.get("PATH", "")
    java_bin_str = str(java_bin)

    if java_bin_str.lower() not in current_path.lower():
        os.environ["PATH"] = java_bin_str + os.pathsep + current_path


def get_synapse_access_token() -> str:
    """
    Gera token Microsoft Entra ID para Azure SQL/Synapse SQL.
    """
    settings = get_settings()
    settings.validate_synapse_settings()

    credential = ClientSecretCredential(
        tenant_id=str(settings.SYNAPSE_TENANT_ID),
        client_id=str(settings.SYNAPSE_CLIENT_ID),
        client_secret=str(settings.SYNAPSE_CLIENT_SECRET),
    )

    return credential.get_token("https://database.windows.net/.default").token


def get_synapse_jdbc_jar_path() -> Path:
    """
    Retorna o caminho do Microsoft JDBC Driver.
    """
    settings = get_settings()
    jdbc_jar = settings.resolved_synapse_jdbc_jar

    if jdbc_jar is None or not jdbc_jar.exists():
        raise RuntimeError(
            "JDBC jar não encontrado. "
            "Coloque o arquivo em backend/drivers/ ou configure SYNAPSE_JDBC_JAR."
        )

    return jdbc_jar


def build_synapse_jdbc_url() -> str:
    """
    Monta URL JDBC para Synapse Serverless/Dedicated SQL.
    """
    settings = get_settings()
    settings.validate_synapse_settings()

    server = _quote_jdbc_value(str(settings.SYNAPSE_SERVER))
    database = _quote_jdbc_value(str(settings.SYNAPSE_DATABASE))

    trust_cert = "true" if settings.SYNAPSE_TRUST_SERVER_CERTIFICATE else "false"

    parts = [
        f"jdbc:sqlserver://{server}:1433",
        f"databaseName={database}",
        "encrypt=true",
        f"trustServerCertificate={trust_cert}",
        f"hostNameInCertificate={settings.SYNAPSE_HOSTNAME_IN_CERTIFICATE}",
        f"loginTimeout={int(settings.SYNAPSE_LOGIN_TIMEOUT_SECONDS)}",
    ]

    return ";".join(parts) + ";"


def get_synapse_connection():
    """
    Abre conexão JDBC com Synapse usando accessToken.

    Observação:
    - Cada chamada abre uma conexão nova.
    - Isso é mais simples e seguro para começar.
    - Depois podemos evoluir para pool/conexão reaproveitada se fizer sentido.
    """
    _ensure_java_home()

    jdbc_jar = get_synapse_jdbc_jar_path()
    jdbc_url = build_synapse_jdbc_url()
    token = get_synapse_access_token()

    conn = jaydebeapi.connect(
        "com.microsoft.sqlserver.jdbc.SQLServerDriver",
        jdbc_url,
        {"accessToken": token},
        str(jdbc_jar),
    )

    return conn


def query_df(
    sql: str,
    params: Optional[Sequence[Any]] = None,
) -> pd.DataFrame:
    """
    Executa uma query e devolve DataFrame.

    Use sempre params para filtros vindos do frontend.
    Evite interpolar datas, praça ou programa direto no SQL.
    """
    if not sql or not str(sql).strip():
        raise ValueError("SQL vazio.")

    conn = get_synapse_connection()

    try:
        return pd.read_sql_query(sql, conn, params=list(params or []))
    finally:
        try:
            conn.close()
        except Exception:
            pass


def test_synapse_connection() -> pd.DataFrame:
    """
    Query mínima para diagnóstico.
    """
    return query_df("SELECT 1 AS ok;")