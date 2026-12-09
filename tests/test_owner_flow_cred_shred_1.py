"""OWNER-FLOW-CRED-SHRED-1 (D-S7CORE75-03 credential delete-after-use, ruled George 2026-12-07 09:51 ET; L-715).

An owner credential file is shredded right after the step that uses it — pass or fail — and never stays on disk
after the flow ends. `of_cred <path>` names it; the next `of_step` shreds it. Its content never reaches stdout or a
log. Each case runs a real bash script in tmp_path; nothing outside tmp_path is read or written.
"""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "scripts" / "owner_flow.sh"
SECRET = "s3cr3t-owner-entry-DO-NOT-PRINT"


def cred(tmp_path, name="owner.cred") -> Path:
    c = tmp_path / name
    c.write_text(SECRET + "\n", encoding="utf-8")
    return c


def run_flow(tmp_path, body: str, session_log: bool = True):
    log = tmp_path / "flow.log"
    sess = tmp_path / "session-log.md"
    script = tmp_path / "flow.sh"
    begin = f'of_begin t2test "{log}"' + (f' "{sess}"' if session_log else "")
    script.write_text(f'#!/bin/bash\nsource "{LIB}" || exit 99\n{begin}\n{body}\n', encoding="utf-8")
    p = subprocess.run(["bash", str(script)], capture_output=True, text=True, timeout=60,
                       env={"PATH": "/usr/bin:/bin", "TMPDIR": str(tmp_path), "HOME": str(tmp_path)})
    log_text = log.read_text(encoding="utf-8") if log.exists() else ""
    sess_text = sess.read_text(encoding="utf-8") if sess.exists() else ""
    return p, log_text, sess_text


def no_leak(p, log, sess):
    for text in (p.stdout, p.stderr, log, sess):
        assert SECRET not in text, "the credential's content was printed or logged"


def test_cs1_pass_the_step_reads_it_then_it_is_gone_and_ready(tmp_path):
    c = cred(tmp_path)
    used = tmp_path / "used.flag"
    body = (f'of_cred "{c}"\n'
            f"of_step O-1-sign-in bash -c 'grep -q owner-entry \"{c}\" && touch \"{used}\"'\n"
            f'of_step O-2-after test ! -e "{c}"\n'
            'of_ready "owner T2"\n')
    p, log, sess = run_flow(tmp_path, body)
    assert p.returncode == 0, (p.returncode, p.stdout, p.stderr)
    assert used.exists(), "the step could not read its credential"
    assert not c.exists(), "the credential is still on disk after its step"
    assert "credential owner.cred shredded after O-1-sign-in (pass)" in p.stdout, p.stdout
    assert "credential owner.cred shredded after O-1-sign-in (pass)" in log, log
    assert p.stdout.strip().splitlines()[-1].startswith("t2test READY: owner T2"), p.stdout
    no_leak(p, log, sess)


def test_cs2_fail_the_step_exits_1_the_credential_is_still_shredded_before_the_stop(tmp_path):
    c = cred(tmp_path)
    body = (f'of_cred "{c}"\n'
            "of_step O-1-sign-in bash -c 'exit 1'\n"
            'of_step O-2-never touch "' + str(tmp_path) + '/o2.done"\n'
            'of_ready "owner T2"\n')
    p, log, sess = run_flow(tmp_path, body)
    assert p.returncode == 1, (p.returncode, p.stdout, p.stderr)
    assert not c.exists(), "a failed step left the credential on disk (D-S7CORE75-03: pass or fail)"
    out = p.stdout
    assert "credential owner.cred shredded after O-1-sign-in (fail)" in out, out
    assert out.index("shredded after O-1-sign-in (fail)") < out.index("STOPPED at O-1-sign-in (exit 1)"), out
    assert "READY" not in out and not (tmp_path / "o2.done").exists()
    no_leak(p, log, sess)


def test_cs3_only_the_next_step_carries_it_a_later_credential_is_its_own(tmp_path):
    a, b = cred(tmp_path, "a.cred"), cred(tmp_path, "b.cred")
    body = (f'of_cred "{a}"\n'
            f'of_step s1 test -e "{b}"\n'
            f'of_cred "{b}"\n'
            f'of_step s2 test ! -e "{a}"\n'
            'of_ready "two creds"\n')
    p, log, sess = run_flow(tmp_path, body)
    assert p.returncode == 0, (p.stdout, p.stderr)
    assert not a.exists() and not b.exists()
    assert "credential a.cred shredded after s1 (pass)" in p.stdout
    assert "credential b.cred shredded after s2 (pass)" in p.stdout
    no_leak(p, log, sess)


def test_cs4_an_early_exit_before_the_step_still_shreds_it(tmp_path):
    c = cred(tmp_path)
    p, log, sess = run_flow(tmp_path, f'of_cred "{c}"\nexit 5\n')
    assert p.returncode == 5, (p.returncode, p.stdout, p.stderr)
    assert not c.exists(), "an early exit left the credential on disk"
    assert "credential owner.cred shredded at exit (its step never ran)" in p.stdout, p.stdout
    no_leak(p, log, sess)


def test_cs5_of_ready_refuses_while_a_named_credential_was_never_used(tmp_path):
    c = cred(tmp_path)
    body = f'of_step s1 true\nof_cred "{c}"\nof_ready "too early"\n'
    p, log, sess = run_flow(tmp_path, body)
    assert p.returncode == 3, (p.returncode, p.stdout)
    assert "READY" not in p.stdout
    assert "not ready: a credential file was named but no step used it" in p.stdout
    assert not c.exists(), "the EXIT trap did not shred the unused credential"
    no_leak(p, log, sess)


def test_cs6_a_missing_or_linked_credential_stops_the_flow_with_exit_2(tmp_path):
    p, _, _ = run_flow(tmp_path, f'of_cred "{tmp_path}/nope.cred"\nof_step s1 true\nof_ready x\n')
    assert p.returncode == 2 and "is not a regular file" in p.stdout and "READY" not in p.stdout, p.stdout
    real = cred(tmp_path, "real.cred")
    link = tmp_path / "link.cred"
    link.symlink_to(real)
    p2, _, _ = run_flow(tmp_path, f'of_cred "{link}"\nof_step s1 true\nof_ready x\n')
    assert p2.returncode == 2 and "link.cred is not a regular file" in p2.stdout, p2.stdout
    assert real.exists(), "a refused symlink must not shred what it points to"


def test_cs7_a_flow_with_no_credential_is_unchanged(tmp_path):
    p, log, _ = run_flow(tmp_path, 'of_step s1 true\nof_ready "plain"\n')
    assert p.returncode == 0
    assert "credential" not in p.stdout and "credential" not in log
    assert p.stdout.strip() == "t2test READY: plain (1 step(s), every one exit 0)", p.stdout
