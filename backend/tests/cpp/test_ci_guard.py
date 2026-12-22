"""The bridge tests must fail, not skip, when CI has no extension or the bridge crashes."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]


def _pytest(prelude: str, *args: str, **env: str) -> subprocess.CompletedProcess:
    code = (f"import sys\n{prelude}\nimport pytest\n"
            "sys.exit(pytest.main(['tests/cpp/test_itch_bridge.py', '--confcutdir=tests/cpp',"
            " '-p', 'no:cacheprovider', '-rs', *sys.argv[1:]]))")
    return subprocess.run([sys.executable, "-c", code, *args], cwd=BACKEND, capture_output=True,
                          text=True, env={**os.environ, **env}, timeout=120)


def test_missing_extension_fails_in_ci():
    proc = _pytest("sys.modules['alphacore_cpp'] = None", CI="true")
    assert proc.returncode not in (0, 5), proc.stdout  # 5: everything skipped at collection
    assert "1 skipped" not in proc.stdout, proc.stdout


def test_bridge_crash_is_a_failure_not_a_skip(tmp_path):
    (tmp_path / "alphacore_cpp.py").write_text("import os\ndef MatchingEngine(*a): os.abort()\n")
    proc = _pytest("", "-k", "parse_order_add_buy", PYTHONPATH=str(tmp_path))
    assert proc.returncode == 1 and "1 failed" in proc.stdout, proc.stdout
