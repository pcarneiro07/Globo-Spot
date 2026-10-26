# backend/app/services/io_service.py

import io
import json
import os
import shutil
import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Optional, Union

import numpy as np
import pandas as pd


def read_csv_robust_from_bytes(data: bytes) -> pd.DataFrame:
    """
    Lê CSV a partir de bytes com fallback real de encoding.
    Compatível com uploads vindos do frontend.
    """
    try:
        text = data.decode("utf-8-sig")
        return pd.read_csv(io.StringIO(text))
    except UnicodeDecodeError:
        pass

    try:
        text = data.decode("utf-8", errors="replace")
        return pd.read_csv(io.StringIO(text))
    except Exception:
        pass

    text = data.decode("latin1", errors="replace")
    return pd.read_csv(io.StringIO(text))


def read_csv_path_robust(path: Union[str, Path]) -> pd.DataFrame:
    """
    Lê CSV do disco com fallback de encoding.
    """
    p = Path(path)

    try:
        return pd.read_csv(p, encoding="utf-8")
    except UnicodeDecodeError:
        pass

    try:
        return pd.read_csv(p, encoding="cp1252")
    except UnicodeDecodeError:
        pass

    return pd.read_csv(p, encoding="latin1")


def atomic_write_csv(
    df: pd.DataFrame,
    target_path: Union[str, Path],
    encoding: str = "utf-8",
) -> None:
    """
    Escrita atômica:
    - grava em arquivo temporário no mesmo diretório;
    - substitui o arquivo final apenas no final.

    Isso reduz risco de corromper mestre se o processo cair no meio.
    """
    target = Path(target_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.stem}__",
        suffix=".tmp",
        dir=str(target.parent),
    )
    os.close(fd)

    tmp_path = Path(tmp_name)

    try:
        df.to_csv(tmp_path, index=False, encoding=encoding)
        os.replace(tmp_path, target)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except Exception:
                pass


def atomic_restore_file(
    source_path: Union[str, Path],
    target_path: Union[str, Path],
) -> None:
    """Restaura um arquivo por substituicao atomica no diretorio de destino."""
    source = Path(source_path)
    target = Path(target_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.stem}__restore_",
        suffix=".tmp",
        dir=str(target.parent),
    )
    os.close(fd)
    tmp_path = Path(tmp_name)

    try:
        shutil.copy2(source, tmp_path)
        os.replace(tmp_path, target)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except Exception:
                pass


def backup_file_if_exists(
    source_path: Union[str, Path],
    backups_dir: Union[str, Path],
    suffix: Optional[str] = None,
) -> Optional[Path]:
    """
    Cria backup do arquivo antes de gravação.
    Não altera o arquivo original.
    """
    src = Path(source_path)

    if not src.exists():
        return None

    bdir = Path(backups_dir)
    bdir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    extra = f"__{suffix}" if suffix else ""
    backup_name = f"{src.stem}__backup_{ts}{extra}{src.suffix}"
    backup_path = bdir / backup_name

    shutil.copy2(src, backup_path)
    return backup_path


def dataframe_preview_records(df: pd.DataFrame, limit: int = 30) -> list[dict[str, Any]]:
    """
    Converte amostra de dataframe para JSON-safe.
    """
    if df is None or df.empty:
        return []

    return df.head(limit).replace({np.nan: None}).to_dict(orient="records")


def json_safe_value(value: Any) -> Any:
    """
    Converte valores pandas/numpy/date para objetos serializáveis.
    """
    if value is None:
        return None

    try:
        if pd.isna(value):
            return None
    except Exception:
        pass

    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat()

    if isinstance(value, date):
        return value.isoformat()

    if isinstance(value, np.integer):
        return int(value)

    if isinstance(value, np.floating):
        return float(value)

    if isinstance(value, np.ndarray):
        return value.tolist()

    return value


def dataframe_to_json_records(df: pd.DataFrame) -> list[dict[str, Any]]:
    if df is None or df.empty:
        return []

    out = df.replace({np.nan: None}).to_dict(orient="records")

    return [
        {str(k): json_safe_value(v) for k, v in row.items()}
        for row in out
    ]


def write_json_log(data: Dict[str, Any], target_path: Union[str, Path]) -> None:
    target = Path(target_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    safe_data = json.loads(json.dumps(data, default=str, ensure_ascii=False))

    with target.open("w", encoding="utf-8") as f:
        json.dump(safe_data, f, ensure_ascii=False, indent=2)
