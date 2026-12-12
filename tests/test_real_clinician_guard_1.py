# filename: tests/test_real_clinician_guard_1.py
"""REAL-CLINICIAN-GUARD-1 (backlog 1496; rule #22, L-755; retro 12-04→12-11 §13 GUARDS-CLOSE; George 2026-12-11 "agree
with recom"; RA-3) — no synthetic / SIT / lane write acts as a real clinician account.

  RC-1  an owner-flow step whose command names a real clinician id stops BEFORE it runs: exit 5, the id named, no
        later step, no READY
  RC-2  the id in the flow's environment stops the step the same way; any case
  RC-3  a step that names none runs as before (READY, exit 0); a named credential is still shredded at the stop
  RC-4  owner_flow.sh's list and real_clinician_guard.py's REAL_CLINICIAN_IDS are the same ids
  RC-5  practitioner_problems: a real id anywhere in the resource ⇒ refused; an unmarked Practitioner ⇒ refused; a
        known synthetic id, a synthetic meta.tag or a "(synthetic)" name ⇒ clear; require_synthetic raises
  RC-6  the CLI: `args` and `practitioner` exit 0 / 1, an unreadable file exit 2 (fails closed)
Each flow runs a real bash script in tmp_path; nothing outside tmp_path is read or written.
"""
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "scripts" / "owner_flow.sh"
GUARD = ROOT / "scripts" / "real_clinician_guard.py"
_spec = importlib.util.spec_from_file_location("real_clinician_guard", GUARD)
rcg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rcg)

REAL = "Practitioner/824403cc-0000-4000-8000-000000000000"


def run_flow(tmp_path, body: str, **env):
    log = tmp_path / "flow.log"
    script = tmp_path / "flow.sh"
    script.write_text(f'#!/bin/bash\nsource "{LIB}" || exit 99\nof_begin rcg "{log}"\n{body}\n', encoding="utf-8")
    p = subprocess.run(["bash", str(script)], capture_output=True, text=True, timeout=60,
                       env={"PATH": "/usr/bin:/bin", "TMPDIR": str(tmp_path), "HOME": str(tmp_path), **env})
    return p, (log.read_text(encoding="utf-8") if log.exists() else "")


def test_rc1_a_step_naming_a_real_clinician_never_runs(tmp_path):
    p, log = run_flow(tmp_path, f'of_step s1 touch "{tmp_path}/s1.done"\n'
                                f'of_step s2-approve touch "{tmp_path}/s2.done" --approver {REAL}\n'
                                f'of_step s3 touch "{tmp_path}/s3.done"\nof_ready "x"\n')
    assert p.returncode == 5, (p.returncode, p.stdout, p.stderr)
    assert "STOPPED at s2-approve (exit 5: names real clinician account 824403cc (in the step's command)" in p.stdout
    assert "REAL-CLINICIAN-GUARD" in log and "READY" not in p.stdout
    assert (tmp_path / "s1.done").exists() and not (tmp_path / "s2.done").exists()
    assert not (tmp_path / "s3.done").exists()


def test_rc2_the_id_in_the_environment_any_case(tmp_path):
    p, _ = run_flow(tmp_path, f'of_step s1 touch "{tmp_path}/s1.done"\nof_ready "x"\n', APPROVER_ID="AB0DEF82-1")
    assert p.returncode == 5 and "ab0def82 (in the environment)" in p.stdout, p.stdout
    assert not (tmp_path / "s1.done").exists()


def test_rc3_a_clean_flow_is_unchanged_and_a_credential_is_still_shredded(tmp_path):
    p, _ = run_flow(tmp_path, f'of_step s1 touch "{tmp_path}/s1.done"\nof_ready "owner T2 on :3004"\n')
    assert p.returncode == 0 and p.stdout.strip().splitlines()[-1] == \
        "rcg READY: owner T2 on :3004 (1 step(s), every one exit 0)", p.stdout
    cred = tmp_path / "owner.cred"
    cred.write_text("secret\n")
    p, _ = run_flow(tmp_path, f'of_cred "{cred}"\nof_step s1 cat "{cred}" {REAL}\nof_ready "x"\n')
    assert p.returncode == 5 and not cred.exists() and "secret" not in p.stdout, (p.returncode, p.stdout)


def test_rc4_the_shell_list_is_the_module_list():
    m = re.search(r"^OF_REAL_CLINICIANS=\(([^)]*)\)", LIB.read_text(encoding="utf-8"), re.MULTILINE)
    assert m and tuple(m.group(1).split()) == rcg.REAL_CLINICIAN_IDS, m
    assert subprocess.run(["bash", "-n", str(LIB)]).returncode == 0


def test_rc5_practitioner_problems():
    real = {"resourceType": "Practitioner", "id": "824403cc-1", "name": [{"text": "Dr K (synthetic)"}]}
    assert rcg.practitioner_problems(real) and "824403cc" in rcg.practitioner_problems(real)[0]
    nested = {"resourceType": "Practitioner", "id": "x", "meta": {"tag": [{"code": "synthetic"}]},
              "identifier": [{"value": "AB0DEF82"}]}
    assert rcg.practitioner_problems(nested)
    unmarked = {"resourceType": "Practitioner", "id": "11111111-2222", "name": [{"text": "Dr Someone"}]}
    assert "no synthetic mark" in rcg.practitioner_problems(unmarked)[0]
    for ok in ({"resourceType": "Practitioner", "id": "ba378a20-43fd-4139-a765-501163a0f8b3"},
               {"resourceType": "Practitioner", "id": "4fb3ea24-9"},
               {"resourceType": "Practitioner", "id": "z", "meta": {"tag": [{"system": "s", "code": "synthetic-e1"}]}},
               {"resourceType": "Practitioner", "id": "z", "name": [{"text": "Dr. Maya Chen-Park (synthetic)"}]}):
        assert rcg.practitioner_problems(ok) == [], ok
    assert rcg.practitioner_problems({"resourceType": "Patient", "id": "4fb3ea24"})
    assert rcg.practitioner_problems("824403cc")
    with pytest.raises(rcg.RealClinicianRefused):
        rcg.require_synthetic(real)
    assert rcg.require_synthetic({"resourceType": "Practitioner", "id": "4fb3ea24"})["id"] == "4fb3ea24"


def test_rc6_the_cli(tmp_path):
    def cli(*args, stdin=None):
        return subprocess.run([sys.executable, str(GUARD), *args], capture_output=True, text=True, input=stdin,
                              timeout=60).returncode
    assert cli("args", "--", "npx", "tsx", "x.ts", "--approver", REAL) == 1
    assert cli("args", "--", "npx", "tsx", "x.ts") == 0
    f = tmp_path / "p.json"
    f.write_text(json.dumps({"resourceType": "Practitioner", "id": "824403cc"}))
    assert cli("practitioner", str(f)) == 1
    assert cli("practitioner", "-", stdin=json.dumps({"resourceType": "Practitioner", "id": "4fb3ea24"})) == 0
    assert cli("practitioner", str(tmp_path / "absent.json")) == 2
    assert cli("nonsense") == 2
