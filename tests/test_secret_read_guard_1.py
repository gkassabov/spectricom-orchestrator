# filename: tests/test_secret_read_guard_1.py
"""SECRET-READ-GUARD-1 — S7-CORE-85 Lane ORCH4 (dream DR-2026-12-16-2; George 2026-12-16 09:42 ET "agree with the rest of
the recs"; RA-3). 12-15 15:3x a redaction slip printed the dev-admin password line of .medplum-admin-credentials.local
into a transcript. executor/hooks/long_wait.py (the executor's PreToolUse Bash hook, no new settings entry) refuses a
raw shell read of a credential file unless piped through scripts/mask_secrets.sh. Run as the CLI runs it: JSON on
stdin, exit 2 + one stderr line; the denial log goes to tmp_path (TONI_GUARDS_HOME).

  SR-1  cat / head / tail / less / grep / sed of .env*, *credentials*, *.secret* → exit 2, "refused raw read of <file>"
  SR-2  piped into the masker → allowed; grep's / sed's pattern naming "credentials" is not a file; sed -i is allowed;
        ls / source of .env are not reads
  SR-3  inside `bash -c '…'` → refused; TONI_SECRET_READ=off → allowed
  SR-4  one NDJSON denial line, source secret-read, in <TONI_GUARDS_HOME>/logs/opx/denials.ndjson
  SR-5  desktop-commander tools (an agent's hook): start_process / read_file / read_multiple_files of a credential file
        refused; their long sleeps and wide greps are not judged here; other tools allowed
  SR-6  scripts/mask_secrets.sh keeps keys and masks values (KEY=, export, key:, JSON, grep prefixes, long tokens)
  SR-7  the wide-grep, pattern-kill and long-wait halves are unchanged on Bash
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "executor" / "hooks" / "long_wait.py"
MASKER = ROOT / "scripts" / "mask_secrets.sh"


def run(command=None, tmp=None, tool="Bash", ti=None, **env):
    e = {"PATH": os.environ["PATH"], "HOME": str(tmp / "home"), "TONI_GUARDS_HOME": str(tmp / "orch")}
    e.update(env)
    data = {"tool_name": tool, "tool_input": ti if ti is not None else {"command": command}, "cwd": str(tmp)}
    return subprocess.run([sys.executable, str(HOOK)], input=json.dumps(data), capture_output=True, text=True, env=e,
                          timeout=30)


@pytest.fixture
def box(tmp_path):
    (tmp_path / "home" / "_eos").mkdir(parents=True)
    (tmp_path / "orch").mkdir()
    return tmp_path


@pytest.mark.parametrize("cmd, file", [
    ("cat .env", ".env"), ("head -n 3 .env.local", ".env.local"), ("tail -5 /x/.medplum-admin-credentials.local",
                                                                   "/x/.medplum-admin-credentials.local"),
    ("less config/app.secret.json", "config/app.secret.json"), ("grep -n MEDPLUM .env", ".env"),
    ("grep -e PASS -- .env.example", ".env.example"), ("sed -n 1,3p credentials.json", "credentials.json"),
    ("cd sub && cat ../.env", "../.env")])
def test_sr1_raw_reads_are_refused(box, cmd, file):
    r = run(cmd, box)
    assert r.returncode == 2 and r.stderr.startswith("🛡 secret read: refused raw read of %s — " % file), r.stderr


@pytest.mark.parametrize("cmd", [
    "cat .env | bash ~/spectricom-orchestrator/scripts/mask_secrets.sh",
    "grep -n MEDPLUM .env | bash scripts/mask_secrets.sh", "grep -n credentials src/lib/x.ts",
    "sed -n 's/credentials/c/p' notes.md", "sed -i 's/a/b/' .env", "ls -la .env", "(set -a; . ./.env; set +a; true)",
    "git grep -n medplum-admin-credentials -- scripts"])
def test_sr2_allowed(box, cmd):
    r = run(cmd, box)
    assert (r.returncode, r.stderr) == (0, ""), r.stderr


def test_sr3_nested_and_switch(box):
    assert run("bash -c 'tail .env'", box).returncode == 2
    r = run("cat .env", box, TONI_SECRET_READ="off")
    assert (r.returncode, r.stderr) == (0, "")


def test_sr4_denial_logged(box):
    assert run("cat .env", box).returncode == 2
    lines = (box / "orch" / "logs" / "opx" / "denials.ndjson").read_text().splitlines()
    rec = json.loads(lines[-1])
    assert rec["source"] == "secret-read" and rec["tool"] == "Bash" and "refused raw read of .env" in rec["detail"]


def test_sr5_desktop_commander_tools(box):
    dc = "mcp__remote-devices__desktop-commander__"
    r = run(tmp=box, tool=dc + "start_process", ti={"command": "cat ~/x/.env", "timeout_ms": 1000})
    assert r.returncode == 2 and "refused raw read of ~/x/.env" in r.stderr
    r = run(tmp=box, tool=dc + "read_file", ti={"path": "/home/u/repo/.medplum-admin-credentials.local"})
    assert r.returncode == 2 and "refused raw read of /home/u/repo/.medplum-admin-credentials.local" in r.stderr
    r = run(tmp=box, tool=dc + "read_multiple_files", ti={"paths": ["/a/b.md", "/a/.env.prod"]})
    assert r.returncode == 2 and "/a/.env.prod" in r.stderr
    for tool, ti in ((dc + "start_process", {"command": "sleep 900"}), (dc + "start_process", {"command": "grep -rn x ~/_eos"}),
                     (dc + "read_file", {"path": "/a/b.md"}), ("Read", {"file_path": "/a/.env"}),
                     (dc + "interact_with_process", {"pid": 1, "input": "print(1)"})):
        r = run(tmp=box, tool=tool, ti=ti)
        assert (r.returncode, r.stderr) == (0, ""), (tool, r.stderr)
    log = json.loads((box / "orch" / "logs" / "opx" / "denials.ndjson").read_text().splitlines()[0])
    assert log["tool"] == dc + "start_process" and log["source"] == "secret-read"


def test_sr6_masker():
    src = ('MEDPLUM_PASS=hunter2secret\nexport TOKEN="abc def"\n# a comment\n\n  "password": "s3cr3t",\n'
           "email: a@b.c\nsk-ABCDEFGHIJKLMNOPQRSTUV\nplain words here\n.env:3:KEY=val\n")
    out = subprocess.run(["bash", str(MASKER)], input=src, capture_output=True, text=True, timeout=30).stdout
    assert out.splitlines() == ["MEDPLUM_PASS=****(13)", "export TOKEN=****(9)", "# a comment", "",
                                '  "password": "****(6)"', "email: ****(5)", "****(25)", "plain words here",
                                ".env:3:KEY=****(3)"]
    assert "hunter2" not in out and "s3cr3t" not in out


def test_sr7_other_halves_unchanged(box):
    assert run("sleep 900", box).returncode == 2
    assert run("grep -rn x ~/_eos", box).returncode == 2
    assert run("pkill -f queue_daemon", box).returncode == 2
    assert run("cat README.md", box).returncode == 0
