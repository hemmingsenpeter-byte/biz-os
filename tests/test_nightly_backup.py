"""The scheduled backup stops the writers, always starts them again, and reports the result."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

NIGHTLY = Path(__file__).resolve().parents[1] / "deploy" / "backups" / "nightly.sh"
PLIST = NIGHTLY.with_name("nz.biz-os.backup.plist")
FAKE_DOCKER = """
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
verb = next(a for a in args if a in {"ps", "stop", "start", "run"})
with Path(os.environ["LOG"]).open("a") as log:
    print(json.dumps(args[args.index(verb):]), file=log)
if verb == os.environ.get("BREAK"):
    sys.exit(1)
if verb == "ps":
    print(os.environ["RUNNING"])
"""


@pytest.fixture
def nightly(tmp_path: Path):  # type: ignore[no-untyped-def]
    home = tmp_path / "backups"
    home.mkdir()
    shutil.copy(NIGHTLY, home / "nightly.sh")
    (tmp_path / "docker.py").write_text(FAKE_DOCKER)
    launcher = f'docker() {{ "{sys.executable}" "{tmp_path}/docker.py" "$@"; }}\n'
    launcher += 'export -f docker\nexec bash "$1"\n'

    def run(backup: str = "exit 0", running: str = "postgres biz-api biz-worker", broken: str = ""):  # type: ignore[no-untyped-def]
        log = tmp_path / "log"
        log.unlink(missing_ok=True)
        (home / "backup.sh").write_text(f'echo \'["backup.sh"]\' >> "$LOG"\n{backup}\n')
        env = {
            "PATH": os.environ["PATH"],
            "LOG": str(log),
            "RUNNING": running.replace(" ", "\n"),
            "BREAK": broken,
        }
        result = subprocess.run(
            ["bash", "-c", launcher, "launchd", str(home / "nightly.sh")],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        return result, calls

    return run


REPORT = ["run", "--rm", "--no-deps", "-T", "biz-api", "biz", "backup-report"]


def test_writers_stop_for_the_backup_and_start_again(nightly) -> None:  # type: ignore[no-untyped-def]
    result, calls = nightly()
    assert result.returncode == 0 and "backup ok" in result.stdout
    assert calls[1:] == [
        ["stop", "biz-worker", "biz-api"],
        ["backup.sh"],
        ["start", "biz-worker", "biz-api"],  # DocuSeal was not running, so it stays off
        [*REPORT, "--ok"],
    ]


@pytest.mark.parametrize("backup", ["exit 1", "kill -TERM $PPID; sleep 0.2; exit 1"])
def test_a_failed_backup_never_leaves_the_business_switched_off(nightly, backup) -> None:  # type: ignore[no-untyped-def]
    result, calls = nightly(backup)
    assert result.returncode != 0
    assert ["start", "biz-worker", "biz-api"] in calls


def test_a_failed_backup_is_reported(nightly) -> None:  # type: ignore[no-untyped-def]
    result, calls = nightly("exit 1")
    assert result.returncode == 1 and "backup failed" in result.stderr
    assert calls[-1] == [*REPORT, "--failed"]


def test_no_backup_is_attempted_while_a_writer_may_be_running(nightly) -> None:  # type: ignore[no-untyped-def]
    result, calls = nightly(broken="stop")
    assert result.returncode == 1
    assert ["backup.sh"] not in calls and calls[-1] == [*REPORT, "--failed"]


def test_an_unrecorded_result_is_a_failure(nightly) -> None:  # type: ignore[no-untyped-def]
    result, _ = nightly(broken="run")
    assert result.returncode == 1 and "could not be recorded" in result.stderr


def test_the_schedule_runs_the_script_that_can_succeed() -> None:
    """Before: launchd ran backup.sh itself, which refuses while the app is up, every night."""
    assert "/deploy/backups/nightly.sh</string>" in PLIST.read_text()


def test_the_console_hears_about_failed_and_missed_backups(fresh_db: str) -> None:
    from datetime import timedelta

    from biz_kernel import db
    from biz_kernel.cli.main import app
    from biz_kernel.health import check_missed, open_alerts
    from biz_kernel.models_registry import import_all_models
    from sqlalchemy import create_engine
    from typer.testing import CliRunner

    engine = create_engine(fresh_db)
    import_all_models()
    db.Base.metadata.create_all(engine)

    def report(flag: str) -> None:
        done = CliRunner().invoke(app, ["backup-report", flag, "--url", fresh_db])
        assert done.exit_code == 0, done.output

    def alerts(later: timedelta = timedelta(0)) -> list[str]:
        with db.session_scope() as s:
            check_missed(s, db.utcnow() + later)
            return [a.kind for a in open_alerts(s) if a.subject.startswith("backup@")]

    report("--ok")
    assert alerts() == []
    report("--failed")
    assert alerts() == ["schedule.failed"]
    report("--ok")
    assert alerts() == []
    assert alerts(timedelta(hours=25)) == []  # a slow night is within the grace
    assert alerts(timedelta(hours=27)) == ["schedule.missed"]
    engine.dispose()
