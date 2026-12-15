"""[AUTOFILL-SCAN-NAMES-1] S7-CORE-85 Lane ORCH: HXS1's step-4 draft was red twice on SCANLIT names its pinset leg had run.
brief_autofill now writes the same honest RULE #8 line for each test file prefire's SCANLIT / GUARD refusal names that
the author's leg ran; one it did not run is TO REVIEW, never written. RA-3. The fixture of tests/test_brief_autofill_1.py
(a scratch repo and brief); prefire.check is replaced, so nothing else is judged here.
  AS-1  a SCANLIT and a GUARD file the leg ran → two RULE #8 lines; said; exit 0 when the final check passes
  AS-2  one the leg did not run → TO REVIEW naming the refusal, not written, exit 1
  AS-3  the scan check judges a copy: without --write the brief is untouched; AUTOFILL_SCAN=off skips the pass
  AS-4  scan_hits reads the two refusal shapes as prefire prints them
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import brief_autofill as af  # noqa: E402
import prefire  # noqa: E402
from tests.test_brief_autofill_1 import env  # noqa: E402,F401  (the shared fixture)

SCAN = ("SCANLIT ❌ PREFIRE-SCAN-LITERAL-GREP — tests/test_gate_cost.py reads source text and holds a name this patch adds "
        "('log_subdir' added to scripts/x.py): run it on the patched tree and name it in '## DRY RUN (pasted)' (or under "
        "'## RULE #8') (S7-CORE-82 retro)")
GUARD = ("GUARD ❌ PREFIRE-PIN-GREP-SCAN-CALLS — tests/test_finish_route_1.py reads source text and walks scripts, "
         "covering scripts/x.py: run it on the patched tree and name it in '## DRY RUN (pasted)' (or under '## RULE #8'; "
         "a passing list-file line names many) (dream DR-2026-12-14-1)")


def checks(first, then=()):
    seen = []

    def check(f, enqueue=False):
        seen.append(Path(f))
        return list(first) if len(seen) == 1 else list(then)
    return check, seen


def test_as1_ran_scan_files_are_written(env, monkeypatch, capsys):
    b, ran = env
    ran.write_text("src/lib/clinical/__tests__/a.test.ts src/lib/clinical/__tests__/b.test.ts "
                   "tests/test_gate_cost.py tests/test_finish_route_1.py")
    check, seen = checks([SCAN, GUARD])
    monkeypatch.setattr(prefire, "check", check)
    assert af.main([str(b), "--ran", str(ran), "--leg", "pinset", "--result", "9 passed", "--write"]) == 0
    text = b.read_text()
    for f in ("tests/test_gate_cost.py", "tests/test_finish_route_1.py"):
        assert "- `%s` — not affected: ran unedited on the patched tree in the author's pinset leg (9 passed)" % f in text
    assert "SCAN: 2 RULE #8 line(s)" in capsys.readouterr().out
    assert seen[0] != b and seen[0].name == b.name


def test_as2_unran_scan_file_is_to_review(env, monkeypatch, capsys):
    b, ran = env
    ran.write_text("src/lib/clinical/__tests__/a.test.ts src/lib/clinical/__tests__/b.test.ts")
    check, _ = checks([SCAN])
    monkeypatch.setattr(prefire, "check", check)
    assert af.main([str(b), "--ran", str(ran), "--write"]) == 1
    assert "test_gate_cost.py" not in b.read_text()
    assert "TO REVIEW: tests/test_gate_cost.py — SCANLIT names it and no leg ran it" in capsys.readouterr().out


def test_as3_copy_only_and_kill_switch(env, monkeypatch):
    b, ran = env
    before = b.read_text()
    ran.write_text("tests/test_gate_cost.py")
    check, seen = checks([SCAN])
    monkeypatch.setattr(prefire, "check", check)
    af.main([str(b), "--ran", str(ran)])
    assert b.read_text() == before
    monkeypatch.setenv(af.SCAN_ENV, "off")
    check, seen = checks([SCAN])
    monkeypatch.setattr(prefire, "check", check)
    af.main([str(b), "--ran", str(ran), "--write"])
    assert "test_gate_cost.py" not in b.read_text() and len(seen) == 1


def test_as4_scan_hits_shapes():
    assert af.scan_hits(["  " + SCAN, GUARD, "PIN ❌ PREFIRE-PIN-GREP — tests/x.py holds what"]) == {
        "tests/test_gate_cost.py": "SCANLIT", "tests/test_finish_route_1.py": "GUARD"}
