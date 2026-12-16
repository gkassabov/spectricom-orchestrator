# filename: tests/test_brief_p2_scope_smoke_1.py
"""BRIEF-P2-SCOPE-1 + PREFIRE-SCRIPT-SMOKE-1 — S7-CORE-85 Lane ORCH4 (dreams DR-2026-12-16-3 and DR-2026-12-16-4; George
2026-12-16 09:42 ET "agree with the rest of the recs"; RA-3). P-2 listed pins the patch does not change (7 of 7 clinical
routes 12-15: "The brief lists them in P-2, but the patch does not change them"); a merged operator script's first real
run crashed in its login (HRR1 reap-sit-leaked-memberships.ts, E-2 12-15 15:3x). Briefs and patches under tmp_path; the
patch text through prefire._pin_patch_texts.

  P2-1  a P-2 test file the patch does not change → P2SCOPE ❌ naming it; one it changes → clean; no patch → not judged
  P2-2  brief_autofill.p2_scope moves the unchanged file to a GATE RUNS line under P-2, keeps the changed one; a P-2
        left with no test file reads "none"; an existing GATE RUNS line is extended, not doubled
  P2-3  brief_autofill main --write does it and says so; AUTOFILL_P2=off / PREFIRE_P2_SCOPE=off skip it
  SS-1  a new scripts/*.ts naming MedplumClient / :8103 with no P-4 → SMOKE ❌; a P-4 running it --dry-run on :8103 → clean
  SS-2  a changed scripts/ file whose merge-target text names psql is judged from that text (git show)
  SS-3  a comment naming Medplum, a test file under scripts/, a non-script path, a deleted script → not judged;
        PREFIRE_SCRIPT_SMOKE=off skips it
  SS-4  check(enqueue=True) carries P2SCOPE and SMOKE lines; check() without enqueue does not
"""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import prefire  # noqa: E402
import brief_autofill  # noqa: E402
from canon_assert import QueueRepo  # noqa: E402


def block(path, lines, kind="added"):
    head = ["diff --git a/%s b/%s" % (path, path)]
    head += ["new file mode 100644", "--- /dev/null"] if kind == "added" else ["--- a/%s" % path]
    head += ["+++ b/%s" % path, "@@ -%s +1,%d @@" % ("0,0" if kind == "added" else "1,1", len(lines))]
    return "\n".join(head + ([] if kind == "added" else ["-old"]) + ["+" + l for l in lines]) + "\n"


PATCH = (block("tests/test_changed_1.py", ["def test_a():", "    assert 1"])
         + block("orchestrator.py", ["y = 2"], kind="modified"))
BRIEF = """#!queue model=claude-opus-5-5 effort=high repo=orchestrator
# T
## Test scope: targeted (D-S7CORE30-05)
## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_changed_1.py` → all passed, 0 failed.
- **P-2:** `python3 -m pytest -q {p2}` → all passed (unedited).
{extra}- **P-3:** `python3 -m py_compile orchestrator.py` → 0.
- **P-4:** {p4}
"""


def brief(tmp_path, p2="tests/test_changed_1.py tests/test_old_pin.py", p4="`git diff --stat main` → ALLOWED only.",
          extra=""):
    p = tmp_path / "00000t1-x.md"
    p.write_text(BRIEF.format(p2=p2, p4=p4, extra=extra))
    return p


@pytest.fixture(autouse=True)
def env(monkeypatch):
    for v in (prefire.P2SCOPE_ENV, prefire.SMOKE_ENV, brief_autofill.P2_ENV):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(prefire, "queue_repo", lambda name: None)


def test_p2_1_scope_judge(tmp_path, monkeypatch):
    monkeypatch.setattr(prefire, "_pin_patch_texts", lambda f: [PATCH])
    got = prefire.p2scope_problems(brief(tmp_path))
    assert len(got) == 1 and got[0].startswith("P2SCOPE ❌ P-2 names `tests/test_old_pin.py`")
    assert prefire.p2scope_problems(brief(tmp_path, p2="tests/test_changed_1.py")) == []
    monkeypatch.setattr(prefire, "_pin_patch_texts", lambda f: [])
    assert prefire.p2scope_problems(brief(tmp_path)) == []


def test_p2_2_autofill_moves_unchanged_pins(tmp_path):
    changed = {"tests/test_changed_1.py", "orchestrator.py"}
    text, said = brief_autofill.p2_scope(brief(tmp_path).read_text(), changed)
    lines = text.splitlines()
    i = next(k for k, l in enumerate(lines) if l.startswith("- **P-2:**"))
    assert "tests/test_changed_1.py" in lines[i] and "test_old_pin" not in lines[i]
    assert lines[i + 1].startswith("- **GATE RUNS:** `tests/test_old_pin.py` — unchanged pins")
    assert said == ["P-2: 1 unchanged pin(s) moved to GATE RUNS (tests/test_old_pin.py)"]
    text, _ = brief_autofill.p2_scope(brief(tmp_path, p2="tests/test_old_pin.py").read_text(), changed)
    assert "- **P-2:** none — the patch changes no test file outside P-1" in text
    gate = "- **GATE RUNS:** `tests/test_x.py` — earlier\n"
    text, _ = brief_autofill.p2_scope(brief(tmp_path, extra=gate).read_text(), changed)
    assert text.count("**GATE RUNS:**") == 1 and "`tests/test_x.py`, `tests/test_old_pin.py`" in text
    assert brief_autofill.p2_scope(brief(tmp_path, p2="tests/test_changed_1.py").read_text(), changed)[1] == []


def test_p2_3_autofill_main_and_switches(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(prefire, "_pin_patch_texts", lambda f: [PATCH])
    monkeypatch.setattr(brief_autofill, "pin_hits", lambda b: ({}, []))
    monkeypatch.setattr(prefire, "check", lambda f, enqueue=False, draft=False: [])
    b = brief(tmp_path)
    brief_autofill.main([str(b), "--write"])
    assert "P-2: 1 unchanged pin(s) moved to GATE RUNS" in capsys.readouterr().out
    assert "**GATE RUNS:** `tests/test_old_pin.py`" in b.read_text()
    monkeypatch.setenv(brief_autofill.P2_ENV, "off")
    b2 = brief(tmp_path)
    brief_autofill.main([str(b2), "--write"])
    assert "GATE RUNS" not in b2.read_text()
    monkeypatch.setenv(prefire.P2SCOPE_ENV, "off")
    assert prefire.p2scope_problems(b2) == []


SCRIPT = ["import { MedplumClient } from '@medplum/core';", "const m = new MedplumClient({ baseUrl: 'http://localhost:8103/' });"]


def test_ss1_live_store_script_needs_a_p4_dry_run(tmp_path, monkeypatch):
    monkeypatch.setattr(prefire, "_pin_patch_texts", lambda f: [block("scripts/reap-x.ts", SCRIPT)])
    got = prefire.smoke_problems(brief(tmp_path))
    assert len(got) == 1 and got[0].startswith("SMOKE ❌ `scripts/reap-x.ts` talks to a live store")
    ok = "`npx tsx scripts/reap-x.ts --dry-run` against synthetic :8103 → plan printed, 0 writes."
    assert prefire.smoke_problems(brief(tmp_path, p4=ok)) == []
    assert prefire.smoke_problems(brief(tmp_path, p4=ok.replace("--dry-run", "--apply"))) != []


def test_ss2_changed_script_read_at_the_merge_target(tmp_path, monkeypatch):
    r = tmp_path / "repo"
    (r / "scripts").mkdir(parents=True)
    (r / "scripts" / "load.sh").write_text("#!/bin/bash\npsql -h localhost -c 'select 1'\n")
    for c in (["init", "-q", "-b", "main"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit",
                                                                "-qm", "b"]):
        subprocess.run(["git", "-C", str(r), *c], check=True, capture_output=True)
    monkeypatch.setattr(prefire, "queue_repo", lambda name: QueueRepo(name=name, path=r, merge_target="main",
                                                                         branch_prefix="o"))
    monkeypatch.setattr(prefire, "_pin_patch_texts", lambda f: [block("scripts/load.sh", ["echo hi"], "modified")])
    got = prefire.smoke_problems(brief(tmp_path))
    assert len(got) == 1 and "`scripts/load.sh`" in got[0] and "psql" in got[0]


def test_ss3_not_judged(tmp_path, monkeypatch):
    for p in (block("scripts/x.py", ["# talks to MedplumClient on :8103 one day"]),
              block("scripts/tests/test_x.py", SCRIPT), block("src/lib/x.ts", SCRIPT),
              "diff --git a/scripts/y.ts b/scripts/y.ts\ndeleted file mode 100644\n--- a/scripts/y.ts\n+++ /dev/null\n"
              "@@ -1,2 +0,0 @@\n-" + "\n-".join(SCRIPT) + "\n"):
        monkeypatch.setattr(prefire, "_pin_patch_texts", lambda f, p=p: [p])
        assert prefire.smoke_problems(brief(tmp_path)) == [], p[:60]
    monkeypatch.setattr(prefire, "_pin_patch_texts", lambda f: [block("scripts/reap-x.ts", SCRIPT)])
    monkeypatch.setenv(prefire.SMOKE_ENV, "off")
    assert prefire.smoke_problems(brief(tmp_path)) == []


def test_ss4_check_carries_them_at_enqueue(tmp_path, monkeypatch):
    monkeypatch.setattr(prefire, "_pin_patch_texts", lambda f: [PATCH + block("scripts/reap-x.ts", SCRIPT)])
    b = brief(tmp_path)
    enq = prefire.check(b, enqueue=True)
    assert any(f.startswith("P2SCOPE ❌") for f in enq) and any(f.startswith("SMOKE ❌") for f in enq)
    assert not any(f.startswith(("P2SCOPE", "SMOKE")) for f in prefire.check(b))
