"""The mod copies one Python rule and reads one Python text; this file keeps both sides in step.

Apart from test_classify.py and test_adapter.py because the self-gate runs those files in a copy that has no tests/mod.
"""

import re
import subprocess
from pathlib import Path

from scripts.ub_gates import adapter, classify, verdict


def test_the_paths_the_mod_rule_is_tested_on_hold_for_classify_refused():
    """isTestPath in hooks/ub-mode-logic.mjs copies refused(): a drift would refuse an acceptance the adapter asks for."""
    text = (Path(__file__).parents[1] / "mod/logic.test.mjs").read_text(encoding="utf-8")
    body = text.partition("test('isTestPath follows classify.refused'")[2]
    lists = [re.findall(r"'([^']+)'", body.partition(f"const {name} = [")[2].partition("]")[0]) for name in ("yes", "no")]
    assert all(lists)
    assert [list(filter(classify.refused, paths)) for paths in lists] == [lists[0], []]


def test_a_preflight_out_of_time_gives_the_one_reason_the_mod_knows_a_time_limit_by(tmp_path, monkeypatch):
    """lateReason in hooks/ub-mode-logic.mjs takes off the words of the adapter: with other words here the mod would tell
    the agent to fix its code, and keep the result for the unchanged tree."""

    def late(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    hook = (Path(__file__).parents[2] / "hooks/ub-mode-logic.mjs").read_text(encoding="utf-8")
    prefix = re.search(r"reasons\[0\]\.replace\(/\^([^/]+)/", hook)[1]
    start = re.search(r"const TIME_LIMIT = .([^\"]+?).\n", hook)[1]
    (tmp_path / ".venv/bin").mkdir(parents=True)
    (tmp_path / ".venv/bin/python").write_text("", encoding="utf-8")
    monkeypatch.setattr(subprocess, "run", late)
    report = adapter._preflight(tmp_path, [], tmp_path, {"project_python": True})
    assert report == {"status": verdict.INCOMPLETE, "reasons": [f"{prefix}{start}python did not finish in 60 s"]}
