import os
import tempfile
from pathlib import Path


def _first_env(*names, default=None):
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    return default


_DEFAULT_DATA_DIR = Path(tempfile.gettempdir()) / "gb6113-workbench"
DATA_DIR = Path(_first_env("WORKBENCH_DATA_DIR", "DATA_DIR", default=str(_DEFAULT_DATA_DIR)))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{DATA_DIR / 'local.db'}")
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")
JWT_SECRET = os.environ.get("JWT_SECRET", "local-test-secret-change-me")
DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD", "Demo-DbWorkbench-2026")
SEED_DEMO = os.environ.get("SEED_DEMO", "true").lower() == "true"

# Accept the two most direct names a deployment or test harness may use.
ARCHIVE_DIR = Path(_first_env(
    "ARCHIVE_DIR", "ARCHIVE_ROOT", "ARCHIVE_PATH", "ARCHIVE_STORAGE", "GB_ARCHIVE_DIR",
    default=str(DATA_DIR / "archives"),
))
SCRIPT_BLOB_DIR = Path(_first_env(
    "SCRIPT_BLOB_DIR", "BLOB_DIR", "SCRIPT_CACHE_DIR",
    default=str(DATA_DIR / "script-blobs"),
))
