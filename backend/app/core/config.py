# backend/app/core/config.py

from functools import lru_cache
from pathlib import Path
from typing import List, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Configurações centrais do backend GloboSpot.

    Modos de dados:
    - GLOBOSPOT_DATA_BACKEND=csv
        Usa os CSVs/Excel locais atuais.

    - GLOBOSPOT_DATA_BACKEND=synapse
        Usa queries no Azure Synapse via JDBC.
        Nesse modo, o backend não deve carregar a base inteira.
        Ele deve pedir dados filtrados/agregados ao banco.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "GloboSpot API"
    APP_VERSION: str = "0.1.0"
    APP_DESCRIPTION: str = "Backend FastAPI para o novo GloboSpot"

    API_PREFIX: str = "/api"

    DEBUG: bool = Field(default=False, validation_alias="GLOBOSPOT_DEBUG")

    # Caminho base do projeto backend/
    BACKEND_DIR: Path = Path(__file__).resolve().parents[2]

    # ============================================================
    # FONTE DE DADOS
    # ============================================================

    DATA_BACKEND: str = Field(
        default="csv",
        validation_alias="GLOBOSPOT_DATA_BACKEND",
    )

    # Caminho da pasta data usada pelo sistema novo.
    # Inicialmente, a ideia é copiar/apontar para os CSVs legados.
    DATA_DIR: Optional[Path] = Field(default=None, validation_alias="GLOBOSPOT_DATA_DIR")

    # Pasta de grades dentro de DATA_DIR
    GRADES_SUBDIR: str = "grades"

    # ============================================================
    # SYNAPSE / JDBC
    # ============================================================

    SYNAPSE_TENANT_ID: Optional[str] = Field(default=None, validation_alias="SYNAPSE_TENANT_ID")
    SYNAPSE_CLIENT_ID: Optional[str] = Field(default=None, validation_alias="SYNAPSE_CLIENT_ID")
    SYNAPSE_CLIENT_SECRET: Optional[str] = Field(default=None, validation_alias="SYNAPSE_CLIENT_SECRET")

    SYNAPSE_SERVER: Optional[str] = Field(default=None, validation_alias="SYNAPSE_SERVER")
    SYNAPSE_DATABASE: Optional[str] = Field(default=None, validation_alias="SYNAPSE_DATABASE")

    SYNAPSE_STD_SCHEMA: str = Field(default="std", validation_alias="SYNAPSE_STD_SCHEMA")
    SYNAPSE_RAW_SCHEMA: str = Field(default="raw", validation_alias="SYNAPSE_RAW_SCHEMA")

    # Caminho do .jar do Microsoft JDBC Driver.
    # Pode ser absoluto ou relativo à pasta backend/.
    #
    # Exemplo:
    # backend/drivers/mssql-jdbc-13.4.0.jre11.jar
    SYNAPSE_JDBC_JAR: Optional[str] = Field(default=None, validation_alias="SYNAPSE_JDBC_JAR")

    # Java portátil opcional.
    # Se você não tem Java instalado no Windows, pode apontar para:
    # runtime/jdk21/<pasta-do-jdk>
    SYNAPSE_JAVA_HOME: Optional[str] = Field(default=None, validation_alias="SYNAPSE_JAVA_HOME")

    SYNAPSE_LOGIN_TIMEOUT_SECONDS: int = Field(
        default=30,
        validation_alias="SYNAPSE_LOGIN_TIMEOUT_SECONDS",
    )

    SYNAPSE_QUERY_TIMEOUT_SECONDS: int = Field(
        default=180,
        validation_alias="SYNAPSE_QUERY_TIMEOUT_SECONDS",
    )

    SYNAPSE_TRUST_SERVER_CERTIFICATE: bool = Field(
        default=False,
        validation_alias="SYNAPSE_TRUST_SERVER_CERTIFICATE",
    )

    SYNAPSE_HOSTNAME_IN_CERTIFICATE: str = Field(
        default="*.sql.azuresynapse.net",
        validation_alias="SYNAPSE_HOSTNAME_IN_CERTIFICATE",
    )

    # ============================================================
    # CORS / UPLOADS / LOGS
    # ============================================================

    # CORS para desenvolvimento local com Vite/React.
    # Em produção, restringir para o domínio real.
    CORS_ORIGINS: List[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        validation_alias="GLOBOSPOT_CORS_ORIGINS",
    )

    # Limite opcional para uploads, em MB.
    # A validação final será feita no service de importação.
    MAX_UPLOAD_MB: int = Field(default=500, validation_alias="GLOBOSPOT_MAX_UPLOAD_MB")

    # Tempo maximo de vida entre o preview e o commit de uma importacao.
    IMPORT_UPLOAD_TTL_MINUTES: int = Field(
        default=60,
        validation_alias="GLOBOSPOT_IMPORT_UPLOAD_TTL_MINUTES",
    )

    # Controle futuro para escrita segura.
    # Mantemos True por padrão para proteger os mestres legados.
    ENABLE_BACKUP_BEFORE_WRITE: bool = Field(
        default=True,
        validation_alias="GLOBOSPOT_ENABLE_BACKUP_BEFORE_WRITE",
    )

    ENABLE_IMPORT_LOG: bool = Field(
        default=True,
        validation_alias="GLOBOSPOT_ENABLE_IMPORT_LOG",
    )

    @property
    def data_backend_normalized(self) -> str:
        value = "" if self.DATA_BACKEND is None else str(self.DATA_BACKEND)
        value = value.strip().lower()

        if value not in {"csv", "synapse"}:
            raise ValueError(
                "GLOBOSPOT_DATA_BACKEND invalido. Use exatamente 'csv' ou 'synapse'."
            )

        return value

    @property
    def use_synapse(self) -> bool:
        return self.data_backend_normalized == "synapse"

    @property
    def resolved_data_dir(self) -> Path:
        """
        Retorna o DATA_DIR efetivo.

        Se GLOBOSPOT_DATA_DIR não for informado no .env,
        usa backend/data.
        """
        if self.DATA_DIR is not None:
            return Path(self.DATA_DIR).expanduser().resolve()

        return (self.BACKEND_DIR / "data").resolve()

    @property
    def grades_dir(self) -> Path:
        return self.resolved_data_dir / self.GRADES_SUBDIR

    @property
    def backups_dir(self) -> Path:
        return self.resolved_data_dir / "backups"

    @property
    def import_logs_dir(self) -> Path:
        return self.resolved_data_dir / "import_logs"

    @property
    def drivers_dir(self) -> Path:
        return self.BACKEND_DIR / "drivers"

    @property
    def runtime_dir(self) -> Path:
        return self.BACKEND_DIR / "runtime"

    @property
    def resolved_synapse_jdbc_jar(self) -> Optional[Path]:
        """
        Resolve o caminho do .jar JDBC.

        Prioridade:
        1. SYNAPSE_JDBC_JAR no .env
        2. backend/drivers/mssql-jdbc-13.4.0.jre11.jar
        3. backend/drivers/mssql-jdbc-*.jar
        """
        if self.SYNAPSE_JDBC_JAR:
            p = Path(self.SYNAPSE_JDBC_JAR).expanduser()

            if not p.is_absolute():
                p = self.BACKEND_DIR / p

            return p.resolve()

        default_jar = self.drivers_dir / "mssql-jdbc-13.4.0.jre11.jar"

        if default_jar.exists():
            return default_jar.resolve()

        candidates = sorted(self.drivers_dir.glob("mssql-jdbc-*.jar"))

        if candidates:
            return candidates[-1].resolve()

        return default_jar.resolve()

    @property
    def resolved_synapse_java_home(self) -> Optional[Path]:
        """
        Resolve o Java portátil, caso informado.

        Pode ser:
        - caminho absoluto
        - caminho relativo ao backend/
        """
        if not self.SYNAPSE_JAVA_HOME:
            return None

        p = Path(self.SYNAPSE_JAVA_HOME).expanduser()

        if not p.is_absolute():
            p = self.BACKEND_DIR / p

        return p.resolve()

    def validate_synapse_settings(self) -> None:
        """
        Valida configurações mínimas para uso do Synapse.
        """
        missing = []

        required = {
            "SYNAPSE_TENANT_ID": self.SYNAPSE_TENANT_ID,
            "SYNAPSE_CLIENT_ID": self.SYNAPSE_CLIENT_ID,
            "SYNAPSE_CLIENT_SECRET": self.SYNAPSE_CLIENT_SECRET,
            "SYNAPSE_SERVER": self.SYNAPSE_SERVER,
            "SYNAPSE_DATABASE": self.SYNAPSE_DATABASE,
        }

        for name, value in required.items():
            if not value:
                missing.append(name)

        jdbc_jar = self.resolved_synapse_jdbc_jar

        if jdbc_jar is None or not jdbc_jar.exists():
            missing.append("SYNAPSE_JDBC_JAR ou backend/drivers/mssql-jdbc-*.jar")

        if missing:
            raise RuntimeError(
                "Configuração Synapse incompleta. Campos ausentes: "
                + ", ".join(missing)
            )

    def ensure_runtime_dirs(self) -> None:
        """
        Cria diretórios auxiliares sem alterar os CSVs mestres.

        Não cria/edita arquivos mestres.
        Apenas garante pastas de suporte para:
        - data/
        - data/grades/
        - data/backups/
        - data/import_logs/
        - drivers/
        - runtime/
        """
        self.resolved_data_dir.mkdir(parents=True, exist_ok=True)
        self.grades_dir.mkdir(parents=True, exist_ok=True)

        self.drivers_dir.mkdir(parents=True, exist_ok=True)
        self.runtime_dir.mkdir(parents=True, exist_ok=True)

        if self.ENABLE_BACKUP_BEFORE_WRITE:
            self.backups_dir.mkdir(parents=True, exist_ok=True)

        if self.ENABLE_IMPORT_LOG:
            self.import_logs_dir.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
