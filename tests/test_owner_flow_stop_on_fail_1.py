"""OWNER-FLOW-STOP-ON-FAIL-1 (Kanban 1258; rule C-1 / L-698, ruled George 2026-12-07 09:51 ET, D-S7CORE75-05 E-2).

scripts/owner_flow.sh is the one runner every owner-flow setup script sources: it stops on the first step that
exits non-zero, names that step and its exit code, and prints READY only when every step passed. S7-CORE-74's
t2now.sh printed READY over an O-1 exit 1 — OF-1 is that run, and it must not say READY.
Each case runs a real bash script in tmp_path; nothing outside tmp_path is read or written.
"""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "scripts" / "owner_flow.sh"


def run_flow(tmp_path, body: str, session_log: bool = False):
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


def three_steps(tmp_path, middle: str) -> str:
    return (f'of_step s1-first touch "{tmp_path}/s1.done"\n'
            f"of_step s2-middle {middle}\n"
            f'of_step s3-last touch "{tmp_path}/s3.done"\n'
            'of_ready "owner T2 on :3004"\n')


def test_of1_the_2nd_of_3_steps_exits_1_no_ready_and_a_non_zero_exit(tmp_path):
    p, log, _ = run_flow(tmp_path, three_steps(tmp_path, "false"))
    assert p.returncode == 1, (p.returncode, p.stdout, p.stderr)
    assert "READY" not in p.stdout and "READY" not in log, (p.stdout, log)
    assert "STOPPED at s2-middle (exit 1)" in p.stdout, p.stdout
    assert "STOPPED at s2-middle (exit 1)" in log, log
    assert (tmp_path / "s1.done").exists()
    assert not (tmp_path / "s3.done").exists(), "a step after the failed one ran"


def test_of2_every_step_passes_ready_is_the_last_line_and_exit_0(tmp_path):
    p, log, _ = run_flow(tmp_path, three_steps(tmp_path, "true"))
    assert p.returncode == 0, (p.returncode, p.stdout, p.stderr)
    lines = p.stdout.strip().splitlines()
    assert lines[-1] == "t2test READY: owner T2 on :3004 (3 step(s), every one exit 0)", lines
    assert sum("READY" in ln for ln in lines) == 1
    for name in ("s1-first ok", "s2-middle ok", "s3-last ok"):
        assert name in log, log
    assert (tmp_path / "s3.done").exists()


def test_of3_the_failed_steps_own_exit_code_is_the_scripts_exit_code(tmp_path):
    p, log, _ = run_flow(tmp_path, three_steps(tmp_path, "bash -c 'exit 7'"))
    assert p.returncode == 7, (p.returncode, p.stdout)
    assert "STOPPED at s2-middle (exit 7)" in p.stdout and "READY" not in p.stdout


def test_of4_ready_with_no_step_run_is_refused(tmp_path):
    p, log, _ = run_flow(tmp_path, 'of_ready "nothing checked"')
    assert p.returncode == 3, (p.returncode, p.stdout)
    assert "READY" not in p.stdout and "not ready: no step ran" in p.stdout


def test_of5_a_step_failed_in_a_subshell_still_blocks_ready(tmp_path):
    body = ('of_step s1-first true\n'
            '( of_step s2-sub false )\n'
            'of_ready "should not print"\n')
    p, log, _ = run_flow(tmp_path, body)
    assert p.returncode == 3, (p.returncode, p.stdout)
    assert "READY" not in p.stdout
    assert "not ready: a step failed (s2-sub, exit 1)" in p.stdout, p.stdout


def test_of6_a_step_with_no_command_stops_the_flow(tmp_path):
    p, log, _ = run_flow(tmp_path, 'of_step lonely\nof_ready "x"')
    assert p.returncode == 2, (p.returncode, p.stdout)
    assert "STOPPED at lonely (exit 2: no command given)" in p.stdout and "READY" not in p.stdout


def test_of7_step_output_goes_to_the_log_not_stdout(tmp_path):
    p, log, _ = run_flow(tmp_path, 'of_step s1 echo step-output-xyz\nof_ready "done"')
    assert p.returncode == 0
    assert "step-output-xyz" in log and "step-output-xyz" not in p.stdout


def test_of8_the_session_log_gets_the_stop_line_and_never_ready(tmp_path):
    p, _, sess = run_flow(tmp_path, three_steps(tmp_path, "false"), session_log=True)
    assert p.returncode == 1
    assert "t2test STOPPED at s2-middle (exit 1)" in sess and "READY" not in sess, sess


def test_of9_the_session_log_gets_ready_when_every_step_passed(tmp_path):
    p, _, sess = run_flow(tmp_path, three_steps(tmp_path, "true"), session_log=True)
    assert p.returncode == 0
    assert "t2test READY: owner T2 on :3004" in sess, sess


def test_of10_set_e_scripts_still_reach_ready(tmp_path):
    p, log, _ = run_flow(tmp_path, "set -e\n" + three_steps(tmp_path, "true"))
    assert p.returncode == 0, (p.returncode, p.stdout, p.stderr)
    assert p.stdout.strip().splitlines()[-1].startswith("t2test READY: ")


def test_of11_a_step_before_of_begin_is_refused(tmp_path):
    script = tmp_path / "nobegin.sh"
    script.write_text(f'#!/bin/bash\nsource "{LIB}" || exit 99\nof_step s1 true\nof_ready "x"\n', encoding="utf-8")
    p = subprocess.run(["bash", str(script)], capture_output=True, text=True, timeout=60)
    assert p.returncode == 2 and "READY" not in p.stdout, (p.returncode, p.stdout)
