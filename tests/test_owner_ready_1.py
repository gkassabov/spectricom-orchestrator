"""[OWNER-STEP-DRY-FRESH-1] [OWNER-DRY-STAMP-1] [OWNER-READY-CHECK-1] [OWNER-READY-CENSUS-1] S7-CORE-87 (dream
DR-2026-12-17-3; L-842; RA-3: only adds a check). The NV1 owner-apply guard named a moved constant (12-16 12:3x) and
the T-1 owner script went to George with no dry run newer than its last edit. Temp git repos and temp scripts only;
nothing here calls a server.
  OR-1  run: the dry-run command runs in the script's folder; the record carries the header (script sha256, repo,
        ref, head, at), the command, its output and the rc footer; the exit is the command's own code
  OR-2  run: a command naming a real clinician id is refused before it runs (exit 5, no record); no command / no
        script / unreadable repo is usage (exit 2)
  OR-3  check: READY with the quoted line only when the record matches the script now, the ref now and rc 0
  OR-4  check: NOT READY names every reason — script edited, ref moved, rc not 0, no footer, no record
  OR-5  check: OWNER_READY=off is said and not judged
  OR-6  census: every *.dry.out record under a folder judged from its own header; UNREADABLE for a foreign file;
        exit 0 only when all READY; depth capped
  OR-7  the guard's id list is real_clinician_guard's (one list, rule #22)
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import owner_ready as orr  # noqa: E402
import real_clinician_guard as rcg  # noqa: E402


def _git(repo, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t")
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=env,
                          check=True).stdout.strip()


@pytest.fixture
def w(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("OWNER_READY", raising=False)
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "base")
    sess = tmp_path / "sess" / "nv"
    sess.mkdir(parents=True)
    script = sess / "owner-apply.sh"
    script.write_text("#!/bin/bash\necho \"dry: $1\"\n")

    def go(*argv):
        capsys.readouterr()
        rc = orr.main(list(argv))
        return rc, capsys.readouterr().out
    return repo, script, go


def test_or1_run_writes_the_stamped_record(w):
    repo, script, go = w
    rc, out = go("run", str(script), "--repo", str(repo), "--", "bash", "owner-apply.sh", "--dry-run")
    assert rc == 0 and "owner-apply.sh rc=0 at" in out
    rec = script.with_name("owner-apply.sh.dry.out")
    text = rec.read_text()
    head = _git(repo, "rev-parse", "main")
    assert text.splitlines()[0] == ("# owner_ready script=%s script_sha256=%s repo=%s ref=main head=%s at=%s"
                                    % (script.resolve(), orr.sha256_of(script), repo, head,
                                       orr.read_record(rec)["at"]))
    assert "$ bash owner-apply.sh --dry-run\ndry: --dry-run\n" in text and text.endswith("# owner_ready rc=0\n")
    r = orr.read_record(rec)
    assert r["head"] == head and r["rc"] == 0 and r["ref"] == "main"
    rc, out = go("run", str(script), "--repo", str(repo), "--out", str(script.parent / "x.dry.out"), "--",
                 "bash", "-c", "echo boom; exit 3")
    assert rc == 3 and orr.read_record(script.parent / "x.dry.out")["rc"] == 3


def test_or2_refusals_and_usage(w):
    repo, script, go = w
    rc, out = go("run", str(script), "--repo", str(repo), "--", "bash", "owner-apply.sh", "--as",
                 "Practitioner/%s-0000" % rcg.REAL_CLINICIAN_IDS[0])
    assert rc == 5 and "REFUSED" in out and rcg.REAL_CLINICIAN_IDS[0] in out
    assert not script.with_name("owner-apply.sh.dry.out").exists()
    assert go("run", str(script), "--repo", str(repo))[0] == 2
    assert go("run", str(script.parent / "nope.sh"), "--repo", str(repo), "--", "true")[0] == 2
    assert go("run", str(script), "--repo", str(repo.parent / "norepo"), "--", "true")[0] == 2
    assert go("check", str(script))[0] == 2                                    # --repo is required
    assert go()[0] == 2


def test_or3_ready_line(w):
    repo, script, go = w
    go("run", str(script), "--repo", str(repo), "--", "bash", "owner-apply.sh", "--dry-run")
    rc, out = go("check", str(script), "--repo", str(repo))
    head = _git(repo, "rev-parse", "main")
    assert rc == 0 and out.startswith("READY owner step owner-apply.sh — dry run ") and (" at %s, rc 0 (" % head[:8]) in out


def test_or4_not_ready_names_every_reason(w):
    repo, script, go = w
    rc, out = go("check", str(script), "--repo", str(repo))
    assert rc == 1 and out.startswith("NOT READY owner step owner-apply.sh — no dry-run record ")
    go("run", str(script), "--repo", str(repo), "--", "bash", "-c", "exit 4")
    script.write_text(script.read_text() + "# edited after the run\n")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "main moved")
    rc, out = go("check", str(script), "--repo", str(repo))
    assert rc == 1 and "the script changed after its dry run" in out and "the dry run ran at" in out
    assert "the dry run ended rc=4" in out and out.count(";") == 2
    rec = script.with_name("owner-apply.sh.dry.out")
    rec.write_text("\n".join(l for l in rec.read_text().splitlines() if "rc=" not in l) + "\n")
    rc, out = go("check", str(script), "--repo", str(repo))
    assert rc == 1 and "no rc footer" in out
    rc, out = go("check", str(script), "--repo", str(repo), "--ref", "no-such-ref")
    assert rc == 1 and "cannot read no-such-ref of" in out


def test_or5_off_switch(w, monkeypatch):
    repo, script, go = w
    monkeypatch.setenv("OWNER_READY", "off")
    rc, out = go("check", str(script), "--repo", str(repo))
    assert rc == 0 and out.strip() == "owner_ready: OWNER_READY=off — not judged, said"


def test_or6_census(w, tmp_path):
    repo, script, go = w
    sess = script.parent.parent
    assert go("census", str(sess)) == (0, "owner_ready census %s: 0 READY, 0 not\n" % sess)
    go("run", str(script), "--repo", str(repo), "--", "bash", "owner-apply.sh", "--dry-run")
    other = script.parent / "t1-apply.sh"
    other.write_text("echo t1\n")
    go("run", str(other), "--repo", str(repo), "--", "bash", "-c", "exit 1")
    (script.parent / "foreign.dry.out").write_text("not ours\n")
    deep = sess / "a" / "b" / "c" / "d" / "e"
    deep.mkdir(parents=True)
    (deep / "deep.dry.out").write_text("ignored, too deep\n")
    rc, out = go("census", str(sess))
    assert rc == 1
    assert "READY owner step owner-apply.sh — dry run " in out
    assert "NOT READY owner step t1-apply.sh — the dry run ended rc=1" in out
    assert "UNREADABLE %s — no owner_ready header" % (script.parent / "foreign.dry.out") in out
    assert "deep.dry.out" not in out and out.strip().endswith(": 1 READY, 2 not")
    assert go("census", str(tmp_path / "nofolder"))[0] == 2


def test_or7_one_id_list():
    assert orr.real_clinician_refusal(["x", "Practitioner/%s" % rcg.REAL_CLINICIAN_IDS[-1]]) is not None
    assert orr.real_clinician_refusal(["bash", "owner-apply.sh", "--dry-run"]) is None
    src = (ROOT / "scripts" / "owner_ready.py").read_text()
    assert "import real_clinician_guard" in src and "REAL_CLINICIAN_IDS = " not in src
