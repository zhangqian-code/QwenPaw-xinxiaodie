"""Test imports for the standalone plugin package."""

import sys
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PLUGIN_ROOT))
sys.path.insert(0, str(REPOSITORY_ROOT / "src"))
