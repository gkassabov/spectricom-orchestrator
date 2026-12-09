# filename: tests/test_handback_guard_prose_fp_1.py
"""[HANDBACK-GUARD-PROSE-FP-1] Kanban 1303 — the handback guard's `in-flight` rule does not flag a handback line that
describes what the shipped code does.

S7-CORE-76: 1289 GATE-PHASE-MACHINE-CLEAR-1 ended INCOMPLETE(executor) — in-flight at line 15, executor exit 0, handback
DONE. Line 15 described the feature: "… If the gate is still running after 7200 s, the leg is refused with exit 7 …".
The `in-flight` rule now carries `excuse_before`: a match whose clause opens with a conditional (if / when / whenever /
unless) describes behaviour, not the executor's own unfinished work.
  P1 the 1289 line (verbatim) flagged at HEAD; clean after.
  P2 the executor's own status still flags: "Tests are still running", "The full suite is still running." …
  P3 a conditional clause does not excuse a later status clause on the same line.
  P4 the loader: `excuse_before` absent ⇒ None; present but empty, not a string or uncompilable ⇒ the rules resolve to
     None (fail closed, as every other config fault).
  P5 every evidence log the config names for `in-flight` still matches, where the live corpus is on this machine.
"""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from canon_assert import check_handback_invariants, load_outstanding_work_rules  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "handback-guard.json"
CORPUS = Path.home() / "spectricom-orchestrator" / "logs"
RULE = "=" * 60

# Verbatim: logs/orchestrator/toni-00000001289-gate-phase-machine-clear-1-20261207-174840.log line 15.
L1289 = ("- **Lane legs (`scripts/heavy_leg.py`):** a lane leg no longer starts while a route's pre-merge gate or a full "
         "gate is running. By default it checks every 15 s and starts once the gate ends. If the gate is still running "
         "after 7200 s, the leg is refused with exit 7 and runs nothing. A gate's own runs (`--gate-call`) and the "
         "executor phase are not held.")


def _rules():
    rules = load_outstanding_work_rules(CONFIG)
    assert rules is not None, "the shipped config must resolve"
    return rules


def _log(tmp_path: Path, output: list[str]) -> Path:
    p = tmp_path / "toni-synthetic.log"
    p.write_text("=== TONI EXECUTION ===\nBatch: synthetic.md\nStarted: 2026-12-07T17:48:40\nCommand: claude\n"
                 f"{RULE}\n\n" + "\n".join(output) + f"\n\n{RULE}\nFinished: 2026-12-07T17:49:59\nExit: 0\n")
    return p


def _in_flight(tmp_path, lines):
    return [v for v in check_handback_invariants(_log(tmp_path, lines), _rules()) if v.rule == "in-flight"]


def test_P1_the_1289_feature_line_is_clean(tmp_path):
    assert _in_flight(tmp_path, ["## STATUS: DONE", "", "**What changed:**", L1289]) == []


@pytest.mark.parametrize("status", [
    "Tests are still running.",
    "The full suite is still running.",
    "- The unit gate is still in progress; I will report the result.",
    "Status: the baseline run is in flight.",
    "The re-run is still executing, so the counts below are partial.",
])
def test_P2_the_executors_own_status_still_flags(tmp_path, status):
    assert [v.line for v in _in_flight(tmp_path, ["## STATUS: DONE", status])] == [status]


def test_P3_a_conditional_clause_does_not_excuse_a_later_status_clause(tmp_path):
    line = "If the gate is still running after 7200 s the leg is refused, and my tests are still running."
    assert [v.line for v in _in_flight(tmp_path, [line])] == [line]


def test_P4_the_in_flight_rule_carries_its_excuse_and_the_loader_fails_closed(tmp_path):
    (rule,) = [r for r in _rules() if r.id == "in-flight"]
    assert rule.excuse_before is not None and rule.excuse_before.flags & re.IGNORECASE
    assert all(r.excuse_before is None for r in _rules() if r.id != "in-flight")
    for bad in ("", 7, "(unclosed"):
        p = tmp_path / "g.json"
        p.write_text(json.dumps({"outstanding_work": [{"id": "a", "regex": "x", "excuse_before": bad}]}))
        assert load_outstanding_work_rules(p) is None, bad


def test_P5_every_in_flight_evidence_log_still_matches():
    entry = next(e for e in json.loads(CONFIG.read_text())["outstanding_work"] if e["id"] == "in-flight")
    found = [CORPUS / sub / name for name in entry["evidence"] for sub in ("clinical-mp", "orchestrator")
             if (CORPUS / sub / name).is_file()]
    if not found:
        pytest.skip(f"live corpus not on this machine: {CORPUS}")
    for f in found:
        assert any(v.rule == "in-flight" for v in check_handback_invariants(f, _rules())), f.name
