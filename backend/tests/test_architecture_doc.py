"""T-HN-008 ARCHITECTURE 涵蓋：scripts/check_architecture.py 要通過。"""
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def test_T_HN_008_architecture_covers_all_files():
    out = subprocess.run([sys.executable, str(REPO / "scripts" / "check_architecture.py")],
                         cwd=REPO, capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
