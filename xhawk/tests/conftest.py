from __future__ import annotations

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ.setdefault("REPOSITORY_TYPE", "nebula")
os.environ.setdefault("RULE_SOURCE", "nebula")
os.environ.setdefault("DEFAULT_SNAPSHOT_ID", "SNAP-20260702-POSTGRES-REALISTIC")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://xhwak:xhwak_secret@localhost:5432/xhwak_db")
