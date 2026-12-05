import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(tmp_path, *args):
    log = tmp_path / "j.jsonl"
    p = subprocess.run([sys.executable, str(ROOT / "run_employee.py"), "--log", str(log), *args],
                       capture_output=True, text=True, cwd=ROOT, timeout=120)
    assert p.returncode == 0, p.stderr
    first = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    return json.loads(p.stdout), first


def test_cli_default_is_fake(tmp_path):
    summary, first = _run(tmp_path)
    assert summary["fake"] is True and first["payload"]["fake"] is True


def test_cli_real_flag_reaches_real_path(tmp_path):
    summary, _ = _run(tmp_path, "--real")
    assert summary["fake"] is False
    assert all(not s["promoted"] for k, s in summary["stages"].items() if k != "s1_implement")
