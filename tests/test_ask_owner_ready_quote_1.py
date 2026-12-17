"""[ASK-OWNER-READY-1] S7-CORE-87 (dream DR-2026-12-17-3; George 2026-12-17 09:55 ET "yes to all five"; L-842; RA-3: only
adds a check). scripts/owner_ready.py (OWN1, Kanban 1856) prints `READY owner step <name> — dry run <at> at <head8>, rc 0
(<record>)`; an owner-step ask to George must quote it, or ask_lint refuses the ask (briefs at enqueue, ask files by
its CLI). AO-1 … AO-6 are text only; AO-7 runs owner_ready.py run / check on a
scratch script and repo.
  AO-1  an ask naming an owner script without its READY line → one OWNER line naming the script; with it → clean
  AO-2  an ask naming two owner scripts and quoting one → refused naming the other
  AO-3  "owner step" with no script needs one READY line; a NOT READY line is no quote
  AO-4  owner_ready.py / owner_flow.sh / owner_alert.py are tools, not owner scripts; prose outside an ask is not read
  AO-5  OWNER_READY=off skips it; a Rec holding a TODO-REASON stub is a rec with no reason
  AO-6  prefire carries it at enqueue (class OWNER, a text class of the finisher's preview); the CLI counts owner lines
  AO-7  the line OWN1's scripts/owner_ready.py check really prints is the quote the lint takes; its NOT READY is not
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import ask_lint  # noqa: E402
import finish_route as fr  # noqa: E402
import prefire  # noqa: E402

READY = ("READY owner step owner-apply-nv1.sh — dry run 2026-12-17T10:12:03 at 1a2b3c4d, rc 0 "
         "(~/_eos/s7core87/nv1/owner-apply-nv1.sh.dry.out)")
REC = "Rec: yes — the dry run passed at the current main"


def ask(body):
    return "# x\n\n## OPEN ITEMS\n1. %s\n\n## STOP\n(a) x\n" % body


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for v in (ask_lint.OWNER_OFF_VAR, ask_lint.OFF_VAR, ask_lint.POOL_OFF_VAR):
        monkeypatch.delenv(v, raising=False)


def test_ao1_owner_script_needs_its_ready_line():
    bad = ask_lint.problems(ask("Run `bash ~/_eos/s7core87/nv1/owner-apply-nv1.sh` on :8103. " + REC), "b.md")
    assert len(bad) == 1 and bad[0].startswith("OWNER ❌ ASK-OWNER-READY — b.md:4 an owner-step ask without its "
                                               "dry-run READY line (no READY line for owner-apply-nv1.sh)")
    assert "owner_ready.py run <script> --repo <dir>" in bad[0] and "OWNER_READY=off skips it" in bad[0]
    good = ask("Run `bash ~/_eos/s7core87/nv1/owner-apply-nv1.sh` on :8103. %s. %s" % (READY, REC))
    assert ask_lint.problems(good, "b.md") == []


def test_ao2_two_scripts_one_quote():
    bad = ask_lint.problems(ask("Run owner-apply-nv1.sh then owner_t1_apply.py. %s. %s" % (READY, REC)), "b.md")
    assert len(bad) == 1 and "(no READY line for owner_t1_apply.py)" in bad[0]


def test_ao3_owner_step_phrase_and_not_ready():
    bad = ask_lint.problems(ask("The owner step for NV1 is yours. " + REC), "b.md")
    assert len(bad) == 1 and "(an owner step with no READY line)" in bad[0]
    assert ask_lint.problems(ask("The owner step for NV1 is yours. %s. %s" % (READY, REC)), "b.md") == []
    nr = "NOT READY owner step owner-apply-nv1.sh — dry run 2026-12-17T10:12:03 at 1a2b3c4d, rc 0 (x)"
    bad = ask_lint.problems(ask("Run owner-apply-nv1.sh. %s. %s" % (nr, REC)), "b.md")
    assert len(bad) == 1 and bad[0].startswith("OWNER ❌")


def test_ao4_tools_and_prose_are_not_owner_scripts():
    for tool in ("scripts/owner_ready.py", "scripts/owner_flow.sh", "owner_alert.py"):
        assert ask_lint.problems(ask("Gemma runs %s after the merge. %s" % (tool, REC)), "b.md") == []
    prose = "# x\n\n## CRITICAL CONTEXT\n- The owner step runs owner-apply-nv1.sh.\n"
    assert ask_lint.problems(prose, "b.md") == []


def test_ao5_off_switch_and_stub_rec(monkeypatch):
    text = ask("Run owner-apply-nv1.sh. " + REC)
    monkeypatch.setenv(ask_lint.OWNER_OFF_VAR, "off")
    assert ask_lint.problems(text, "b.md") == []
    monkeypatch.delenv(ask_lint.OWNER_OFF_VAR)
    stub = ask_lint.problems(ask("Keep it off. Rec: TODO-REASON — the call and the why"), "b.md")
    assert len(stub) == 1 and "`Rec:` holds a TODO-REASON stub" in stub[0]


def test_ao6_prefire_class_and_cli(tmp_path, capsys):
    b = tmp_path / "b.md"
    b.write_text(ask("Run owner-apply-nv1.sh. " + REC))
    got = prefire.ask_problems(b)
    assert len(got) == 1 and prefire.draft_class(got[0]) == "OWNER" and "OWNER" in fr.PREVIEW_TEXT
    assert ask_lint.main([str(b)]) == ask_lint.EXIT_REFUSED
    assert "1 ask(s), 0 without a rec, 1 owner line(s)" in capsys.readouterr().out


def test_ao7_owner_ready_check_line_is_the_quote(tmp_path, monkeypatch, capsys):
    import os
    import subprocess
    import owner_ready as orr
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t")
    repo = tmp_path / "repo"
    repo.mkdir()
    for args in (("init", "-q", "-b", "main"), ("commit", "-q", "--allow-empty", "-m", "base")):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)
    script = tmp_path / "sess" / "owner-apply-nv1.sh"
    script.parent.mkdir(parents=True)
    script.write_text("#!/bin/bash\necho \"dry: $1\"\n")
    assert orr.main(["run", str(script), "--repo", str(repo), "--", "bash", "owner-apply-nv1.sh", "--dry-run"]) == 0
    capsys.readouterr()
    assert orr.main(["check", str(script), "--repo", str(repo)]) == 0
    ready = [l for l in capsys.readouterr().out.splitlines() if l.startswith("READY owner step ")][0]
    text = ask("Run `bash %s` on :8103. %s. %s" % (script, ready, REC))
    assert ask_lint.problems(text, "b.md") == []
    script.write_text("#!/bin/bash\necho changed\n")
    assert orr.main(["check", str(script), "--repo", str(repo)]) == 1
    nr = [l for l in capsys.readouterr().out.splitlines() if l.startswith("NOT READY owner step ")][0]
    bad = ask_lint.problems(ask("Run `bash %s`. %s. %s" % (script, nr, REC)), "b.md")
    assert len(bad) == 1 and bad[0].startswith("OWNER ❌")
