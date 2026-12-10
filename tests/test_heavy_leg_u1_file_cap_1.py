"""[HEAVY-LEG-U1-FILE-CAP-1] + [HEAVY-LEG-U1-RULE-TEXT-1] U-1 (D-S7CORE70-04) tightened by George 2026-12-10 15:12 ET
(AUTHORING-RULES TIGHTENED: no hand-built "neighbours", "related" or "measure" lists pre-READY): a pre-READY vitest
`run` leg whose distinct file operands (after --files-from) number more than U1_FILE_CAP (25) is refused (exit 6, the
rule id, the count and the cap printed, nothing run, before any lock wait) unless --gate-call marks a gate's own run;
the files a RULE #8 grant re-pins are named with --granted-files and not counted. Every U-1 refusal names where the
rule is written and the lean set to run instead. Tmp dirs, a tmp lock and a tmp queue-state only; never the live
heavy.lock, queue or daemon state."""
import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HL = ROOT / "scripts" / "heavy_leg.py"
sys.path.insert(0, str(ROOT / "scripts"))
import heavy_leg  # noqa: E402

CAP_RULE = "D-S7CORE70-04 U-1 file cap"
KINDS = ("route-gate", "full-gate", "nightly", "on-demand-full-gate")


def fake_vitest(tmp: Path) -> Path:
    """An executable named `vitest` that records its argv to $HL_OUT."""
    p = tmp / "bin" / "vitest"
    p.parent.mkdir(exist_ok=True)
    p.write_text("#!%s\nimport json, os, sys\nopen(os.environ['HL_OUT'], 'w').write(json.dumps(sys.argv[1:]))\n"
                 % sys.executable)
    p.chmod(0o755)
    return p


def files(n: int, stem: str = "src/__tests__/f") -> list:
    return ["%s%02d.test.ts" % (stem, i) for i in range(n)]


def run(tmp: Path, *args):
    env = dict(os.environ, HL_OUT=str(tmp / "argv.json"))
    env.pop("HEAVY_LOCK", None)
    return subprocess.run([sys.executable, str(HL), *args], capture_output=True, text=True, env=env, timeout=60)


def base(tmp: Path, *extra):
    q = tmp / "queue-state.json"
    q.write_text(json.dumps({"current_batch": None, "full_gate_running": None}))
    return ("run", "--state", str(tmp / "s.json"), "--lock", str(tmp / "heavy.lock"), "--lock-wait", "1",
            "--queue-state", str(q), "--queue-dir", str(tmp / "queue"), "--watch-every", "0.2", *extra)


def state(tmp: Path) -> dict:
    return json.loads((tmp / "s.json").read_text())


def ran(tmp: Path) -> list:
    return json.loads((tmp / "argv.json").read_text())


def refused_by_cap(tmp: Path, r, n: int) -> str:
    assert r.returncode == 6, r
    assert not (tmp / "argv.json").exists(), "the leg ran"
    st = state(tmp)
    last = st["lines"][-1]
    assert st["state"] == "refused" and CAP_RULE in last, st
    assert "names %d files, cap 25" % n in last, last
    assert CAP_RULE in r.stdout and "cap 25" in r.stdout, r.stdout
    return last


# ── C · refused: a pre-READY vitest run leg over the cap ──────────────────────────────────────────────────────────────
def test_c1_operands_over_the_cap_are_refused_with_the_rule_count_and_cap(tmp_path):
    v = fake_vitest(tmp_path)
    r = run(tmp_path, *base(tmp_path), "--", str(v), "run", "--project", "app", "--maxWorkers=2", *files(26))
    refused_by_cap(tmp_path, r, 26)
    assert state(tmp_path)["u1_files"] == {"counted": 26, "cap": 25, "granted": 0}


def test_c2_a_files_from_list_over_the_cap_is_refused(tmp_path):
    """Lane SIG's shape (S7-CORE-79): `npx vitest run --project app --maxWorkers=2 <the related set by hand>`."""
    v = fake_vitest(tmp_path)
    (tmp_path / "list.txt").write_text("\n".join(files(434)) + "\n")
    r = run(tmp_path, *base(tmp_path, "--files-from", str(tmp_path / "list.txt")),
            "--", "npx", "--no-install", str(v), "run", "--project", "app", "--maxWorkers=2", "{files}")
    refused_by_cap(tmp_path, r, 434)


def test_c3_refused_before_any_lock_wait(tmp_path):
    """The refusal comes first: a held heavy.lock is never waited on for a leg the cap refuses (exit 6, not 4)."""
    v = fake_vitest(tmp_path)
    fd = os.open(str(tmp_path / "heavy.lock"), os.O_RDWR | os.O_CREAT)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        r = run(tmp_path, *base(tmp_path), "--", str(v), "run", *files(30))
    finally:
        os.close(fd)
    refused_by_cap(tmp_path, r, 30)


# ── A · allowed: at or under the cap, the count and the cap printed ─────────────────────────────────────────────────
def test_a1_at_the_cap_runs_and_prints_the_count_and_the_cap(tmp_path):
    v = fake_vitest(tmp_path)
    r = run(tmp_path, *base(tmp_path), "--", str(v), "run", "--maxWorkers=2", *files(25))
    assert r.returncode == 0, r
    assert ran(tmp_path) == ["run", "--maxWorkers=2", *files(25)]
    st = state(tmp_path)
    assert st["u1_files"] == {"counted": 25, "cap": 25, "granted": 0}
    assert any("U-1 file cap: 25 file(s) counted, cap 25" in ln for ln in st["lines"]), st["lines"]
    assert "cap 25" in r.stdout


def test_a2_a_repeated_operand_counts_once(tmp_path):
    v = fake_vitest(tmp_path)
    r = run(tmp_path, *base(tmp_path), "--", str(v), "run", *files(25), *files(5))
    assert r.returncode == 0, r
    assert state(tmp_path)["u1_files"]["counted"] == 25


def test_a3_a_leg_that_is_not_vitest_run_is_not_counted(tmp_path):
    r = run(tmp_path, *base(tmp_path), "--", sys.executable, "-c", "print('tsc stand-in')", *files(40))
    assert r.returncode == 0, r
    st = state(tmp_path)
    assert "u1_files" not in st
    assert not any("U-1 file cap" in ln for ln in st["lines"])


# ── B · a gate's own run passes ─────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("kind", KINDS)
def test_b1_each_gate_call_runs_a_long_list(tmp_path, kind):
    v = fake_vitest(tmp_path)
    r = run(tmp_path, *base(tmp_path, "--gate-call", kind), "--", str(v), "run", *files(60))
    assert r.returncode == 0, r
    assert ran(tmp_path) == ["run", *files(60)]
    st = state(tmp_path)
    assert st["gate_call"] == kind and "u1_files" not in st


# ── G · the files a RULE #8 grant re-pins run whole and are not counted ─────────────────────────────────────────────
def test_g1_granted_files_are_not_counted(tmp_path):
    v = fake_vitest(tmp_path)
    pins = files(10, "src/__tests__/pin")
    (tmp_path / "granted.txt").write_text("\n".join(pins) + "\n")
    r = run(tmp_path, *base(tmp_path, "--granted-files", str(tmp_path / "granted.txt")),
            "--", str(v), "run", *files(20), *pins)
    assert r.returncode == 0, r
    assert ran(tmp_path) == ["run", *files(20), *pins]
    st = state(tmp_path)
    assert st["u1_files"] == {"counted": 20, "cap": 25, "granted": 10}
    assert any("20 file(s) counted, cap 25; 10 granted" in ln for ln in st["lines"]), st["lines"]


def test_g2_granted_files_do_not_hide_an_ungranted_excess(tmp_path):
    v = fake_vitest(tmp_path)
    pins = files(3, "src/__tests__/pin")
    (tmp_path / "granted.txt").write_text("\n".join("./" + p for p in pins) + "\n")   # `./x` and `x` are one file
    r = run(tmp_path, *base(tmp_path, "--granted-files", str(tmp_path / "granted.txt")),
            "--", str(v), "run", *files(26), *pins)
    last = refused_by_cap(tmp_path, r, 26)
    assert "3 granted" in last
    assert state(tmp_path)["u1_files"] == {"counted": 26, "cap": 25, "granted": 3}


def test_g3_an_unreadable_or_empty_granted_list_is_refused(tmp_path):
    v = fake_vitest(tmp_path)
    r = run(tmp_path, *base(tmp_path, "--granted-files", str(tmp_path / "missing.txt")), "--", str(v), "run", "a.ts")
    assert r.returncode == 3, r
    assert not (tmp_path / "argv.json").exists()
    (tmp_path / "empty.txt").write_text("\n \n")
    r = run(tmp_path, *base(tmp_path, "--granted-files", str(tmp_path / "empty.txt")), "--", str(v), "run", "a.ts")
    assert r.returncode == 3, r
    assert not (tmp_path / "argv.json").exists()


# ── S · the switch, the constants ───────────────────────────────────────────────────────────────────────────────────
def test_s1_the_cap_constants_sit_beside_the_e1_switch():
    assert heavy_leg.U1_FILE_CAP == 25 and heavy_leg.U1_CAP_RULE == CAP_RULE
    assert heavy_leg.U1_CAP_RULE.startswith(heavy_leg.U1_RULE) and heavy_leg.EXIT_U1 == 6
    cmd = ["vitest", "run", *files(40)]
    counted, kept = heavy_leg.u1_file_count(cmd, None, [])
    assert len(counted) == 40 and kept == []
    assert heavy_leg.u1_file_count(cmd, "route-gate", []) is None
    assert heavy_leg.u1_file_count(["vitest", "related", "a.ts"], None, []) is None


def test_s2_the_e1_switch_off_lifts_the_cap(monkeypatch):
    monkeypatch.setattr(heavy_leg, "U1_ON_E1", False)
    assert heavy_leg.u1_file_count(["vitest", "run", *files(40)], None, []) is None


# ── T · every U-1 refusal names where the rule is written and what to run instead (HEAVY-LEG-U1-RULE-TEXT-1) ──────
def test_t1_the_cap_and_related_refusals_name_the_rule_and_the_lean_set(tmp_path):
    v = fake_vitest(tmp_path)
    r = run(tmp_path, *base(tmp_path), "--", str(v), "run", *files(26))
    assert r.returncode == 6, r
    cap_line = state(tmp_path)["lines"][-1]
    r = run(tmp_path, *base(tmp_path), "--", str(v), "related", "--run", "src/a.ts")
    assert r.returncode == 6, r
    rel_line = state(tmp_path)["lines"][-1]
    for line in (cap_line, rel_line):
        assert "rule: " + heavy_leg.U1_WHERE in line, line
        assert "run instead: " + heavy_leg.U1_LEAN in line, line
        assert "George 2026-12-10 15:12 ET" in line and "TIGHTENED" in line, line
