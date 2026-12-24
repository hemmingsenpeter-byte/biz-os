"""Work handed to the owner stays open: passing a task on never marks it done."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]


def _closed_after_escalating(sop: dict[str, Any]) -> list[str]:
    """Escalation steps with no later stop under the same condition."""
    steps = sop["steps"]
    return [
        step["id"]
        for i, step in enumerate(steps)
        if step.get("packet") == "escalation.raised"
        and not any(
            later["kind"] == "stop" and later.get("when") == step.get("when")
            for later in steps[i + 1 :]
        )
    ]


def test_every_escalation_leaves_its_task_open() -> None:
    sops = sorted(ROOT.glob("roles/*/sops/*.yaml"))
    assert sops
    bad = {
        f"{path.parent.parent.name}/{path.stem}": found
        for path in sops
        if (found := _closed_after_escalating(yaml.safe_load(path.read_text())))
    }
    assert bad == {}, f"these end as done after handing the work over: {bad}"


def test_the_check_notices_a_missing_stop() -> None:
    raised = {"id": "tell", "kind": "publish", "packet": "escalation.raised", "when": "a == b"}
    stop = {"id": "wait", "kind": "stop", "when": "a == b"}
    assert _closed_after_escalating({"steps": [raised]}) == ["tell"]
    assert _closed_after_escalating({"steps": [stop, raised]}) == ["tell"]
    assert _closed_after_escalating({"steps": [raised, {**stop, "when": "a == c"}]}) == ["tell"]
    assert _closed_after_escalating({"steps": [raised, stop]}) == []
