"""[LIVE-GIT-GUARD-1] bundle LGG1 — LIVE-GIT-GUARD-1 (the judgement and the shim), LIVE-GIT-GUARD-EXEMPT-1 (the live
route, the orchestrator-tool exemption, the kill switch, fail-open) and LIVE-GIT-GUARD-INSTALL-1 (install, uninstall,
status, census). D-S7CORE40-13: under a live route only log / show / ls-files / rev-parse / cat-file / ls-remote, a push
of main and `worktree add --detach` run in the live checkout. tmp_path only: a stand-in live checkout, state folder,
log and real git; nothing here touches ~/spectricom-clinical-mp, ~/bin or the daemon's state."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import live_git_guard as g  # noqa: E402

ROUTE = "00x-some-route-bundle-1"


@pytest.fixture
def box(tmp_path):
    live = tmp_path / "spectricom-clinical-mp"
    (live / "src" / "lib").mkdir(parents=True)
    (live / ".git").mkdir()
    state = tmp_path / "state"
    state.mkdir()
    orch = tmp_path / "orch"
    (orch / "scripts").mkdir(parents=True)
    return {"live": live, "state": state, "orch": orch, "tmp": tmp_path, "log": tmp_path / "guard.jsonl"}


def fire(state: Path, pid=None, batch=ROUTE):
    (state / "running-clinical-mp.json").write_text(json.dumps({"pid": str(pid or os.getpid()), "batch_id": batch}))


def judge(box, argv, cwd=None, env=None, ancestry=()):
    return g.decide(argv, str(cwd or box["live"]), env or {}, str(box["live"]), box["state"], box["orch"], ancestry)


ALLOWED = [
    ["log", "--oneline", "-3", "main"], ["show", "main:src/x.ts"], ["ls-files", "src"], ["rev-parse", "main"],
    ["cat-file", "-p", "HEAD"], ["ls-remote", "origin", "refs/heads/main"], ["merge-base", "--is-ancestor", "abc", "main"],
    ["rev-list", "--count", "origin/main..main"], ["archive", "main"], ["branch", "--show-current"],
    ["worktree", "add", "--detach", "/tmp/wt", "abc"], ["push", "origin", "refs/heads/main"], ["push", "origin", "main"],
    ["push", "-q", "origin", "main:main"], ["--no-optional-locks", "log", "-1"], ["-c", "core.pager=cat", "show", "HEAD"],
    ["--version"],
]
REFUSED = [
    ["grep", "-n", "x"], ["diff", "main"], ["status", "--short"], ["ls-tree", "-r", "HEAD"], ["apply", "--check", "p.patch"],
    ["fetch"], ["checkout", "main"], ["stash"], ["reset", "--hard"], ["commit", "-m", "x"], ["st"],
    ["worktree", "add", "/tmp/wt"], ["worktree", "add", "--detach", "-b", "x", "/tmp/wt"], ["worktree", "remove", "/tmp/wt"],
    ["push", "origin", "feature"], ["push", "--force", "origin", "main"], ["push", "origin", "+main"], ["push", "origin"],
    ["push", "origin", "HEAD:main"], ["push", "--delete", "origin", "main"], ["branch", "-D", "x"], ["branch"],
]


# ── LG-1 · the allowed list runs under a live route ────────────────────────────
@pytest.mark.parametrize("argv", ALLOWED, ids=lambda a: " ".join(a))
def test_LG1_allowed_commands_run_under_a_live_route(box, argv):
    fire(box["state"])
    v = judge(box, argv)
    assert v.run and v.verdict == "allowed", v


# ── LG-2 · everything else is refused, naming the rule, the route and the list ─
@pytest.mark.parametrize("argv", REFUSED, ids=lambda a: " ".join(a))
def test_LG2_other_commands_are_refused_under_a_live_route(box, argv):
    fire(box["state"])
    v = judge(box, argv)
    assert not v.run and v.verdict == "refused", v
    line = g.refusal_line(v, argv)
    assert "D-S7CORE40-13" in line and ROUTE in line and g.ALLOWED_TEXT in line


# ── LG-3 · no live route: everything runs; an unreadable marker fails closed ───
def test_LG3_no_route_dead_pid_and_unreadable_marker(box):
    assert judge(box, ["grep", "x"]).verdict == "no-route"
    p = subprocess.Popen(["true"])
    p.wait()
    fire(box["state"], pid=p.pid)
    assert judge(box, ["grep", "x"]).verdict == "no-route"
    (box["state"] / "running-clinical-mp.json").write_text("{not json")
    v = judge(box, ["grep", "x"])
    assert not v.run and v.route.startswith("unreadable")


# ── LG-4 · the target: cwd, -C chains, --git-dir, GIT_DIR, symlinks; a look-alike is not live ─
def test_LG4_target_resolution(box):
    fire(box["state"])
    other = box["tmp"] / "spectricom-clinical-mp-copy"
    other.mkdir()
    assert not judge(box, ["grep", "x"], cwd=box["live"] / "src" / "lib").run
    assert not judge(box, ["-C", str(box["live"]), "grep", "x"], cwd=other).run
    assert not judge(box, ["-C", "spectricom-clinical-mp", "-C", "src", "grep", "x"], cwd=box["tmp"]).run
    assert not judge(box, ["--git-dir=%s" % (box["live"] / ".git"), "diff"], cwd=other).run
    assert not judge(box, ["--work-tree", str(box["live"]), "status"], cwd=other).run
    assert not judge(box, ["diff"], cwd=other, env={"GIT_DIR": str(box["live"] / ".git")}).run
    link = box["tmp"] / "alias"
    link.symlink_to(box["live"])
    assert not judge(box, ["grep", "x"], cwd=link).run
    v = judge(box, ["grep", "x"], cwd=other)
    assert v.run and v.verdict == "not-live"


# ── LG-5 · an orchestrator tool ancestor is exempt; the runners and other callers are not ─
def test_LG5_orchestrator_tool_ancestry(box):
    fire(box["state"])
    orch = box["orch"]
    for name in ("queue_daemon.py", "orchestrator.py", "prefire.py"):
        (orch / name).write_text("")
    for name in ("finish_route.py", "heavy_leg.py", "lane_proc.py"):
        (orch / "scripts" / name).write_text("")
    exempt = [
        [(["bash", "-c", "x"], "/"), (["/usr/bin/python3", "-u", str(orch / "queue_daemon.py")], "/")],
        [(["python3", "orchestrator.py", "run"], str(orch))],
        [(["python3", "-I", "-X", "utf8", "scripts/finish_route.py", "--dry", "r.json"], str(orch))],
        [(["python3", str(orch / "scripts" / "lane_proc.py"), "reap", "--dir", "d"], "/")],
    ]
    for anc in exempt:
        v = judge(box, ["status"], ancestry=anc)
        assert v.run and v.verdict == "exempt", (anc, v)
    refused = [
        [(["python3", str(orch / "scripts" / "heavy_leg.py"), "run", "--", "git"], "/")],
        [(["python3", "scripts/lane_proc.py", "spawn", "--dir", "d", "--", "git", "grep"], str(orch))],
        [(["python3", str(orch / "prefire.py"), "--", "git"], "/")],
        [(["python3", "-m", "pytest"], str(orch))],
        [(["python3", "/elsewhere/orchestrator.py"], "/")],
        [(["bash", str(orch / "queue_daemon.py")], "/")],
        [],
    ]
    for anc in refused:
        assert not judge(box, ["status"], ancestry=anc).run, anc
    v = judge(box, ["status"], env={g.NO_EXEMPT_ENV: "1"}, ancestry=exempt[1])
    assert not v.run


# ── LG-6 · the kill switch: the call runs, logged as bypassed ──────────────────
def test_LG6_kill_switch_env_and_file(box):
    fire(box["state"])
    for env in ({"LIVE_GIT_GUARD": "off"}, {"LIVE_GIT_GUARD": "OFF"}):
        v = judge(box, ["grep", "x"], env=env)
        assert v.run and v.verdict == "bypassed"
    assert not judge(box, ["grep", "x"], env={"LIVE_GIT_GUARD": "on"}).run
    (box["state"] / g.OFF_FILE).write_text("")
    v = judge(box, ["grep", "x"])
    assert v.run and v.verdict == "bypassed" and "state/" in v.why


# ── LG-7 · check: refusals and bypasses are logged, one JSON line each; allowed calls write nothing ─
def test_LG7_check_logs_refusals_only(box, monkeypatch, capsys):
    fire(box["state"])
    env = {"LIVE_GIT_GUARD_LIVE_DIR": str(box["live"]), "LIVE_GIT_GUARD_STATE_DIR": str(box["state"]),
           "LIVE_GIT_GUARD_LOG": str(box["log"])}
    assert g.cmd_check(["log", "-1"], env=env, cwd=str(box["live"]), ancestry=[]) == 0
    assert not box["log"].exists()
    assert g.cmd_check(["grep", "-n", "x"], env=env, cwd=str(box["live"]), ancestry=[]) == g.REFUSED_EXIT
    assert "D-S7CORE40-13" in capsys.readouterr().err
    assert g.cmd_check(["diff"], env=dict(env, LIVE_GIT_GUARD="off"), cwd=str(box["live"]), ancestry=[]) == 0
    rows = [json.loads(x) for x in box["log"].read_text().splitlines()]
    assert [(r["verdict"], r["command"], r["route"]) for r in rows] == [("refused", "grep", ROUTE), ("bypassed", "diff", ROUTE)]
    monkeypatch.setattr(g, "LOG_MAX_BYTES", 10)
    g.record(box["log"], g.Verdict(False, "refused", "x", ROUTE, None, "grep"), ["grep"], "/")
    assert Path(str(box["log"]) + ".1").exists() and len(box["log"].read_text().splitlines()) == 1


def _shim_box(box, guard_src=None):
    bindir = box["tmp"] / "shimroot"
    (bindir / "bin").mkdir(parents=True)
    (bindir / "scripts").mkdir()
    shutil.copy(ROOT / "bin" / "git", bindir / "bin" / "git")
    (bindir / "scripts" / "live_git_guard.py").write_text(guard_src if guard_src is not None else (ROOT / "scripts" / "live_git_guard.py").read_text())
    real = box["tmp"] / "realgit"
    out = box["tmp"] / "real.out"
    real.write_text("#!/usr/bin/env python3\nimport json, sys\nopen(%r, 'w').write(json.dumps({'argv': sys.argv[1:], 'stdin': sys.stdin.read()}))\nsys.exit(7)\n" % str(out))
    real.chmod(0o755)
    env = dict(os.environ, LIVE_GIT_GUARD_REAL_GIT=str(real), LIVE_GIT_GUARD_LIVE_DIR=str(box["live"]),
               LIVE_GIT_GUARD_STATE_DIR=str(box["state"]), LIVE_GIT_GUARD_LOG=str(box["log"]), LIVE_GIT_GUARD_NO_EXEMPT="1")
    env.pop("LIVE_GIT_GUARD", None)
    return bindir / "bin" / "git", out, env


def _run(shim, args, cwd, env, stdin=""):
    return subprocess.run(["bash", str(shim)] + args, cwd=str(cwd), env=env, input=stdin, capture_output=True, text=True, timeout=60)


# ── LG-8 · the shim: arguments, stdin and exit code pass through; a refusal never runs git ─
def test_LG8_shim_passes_through_and_refuses(box):
    fire(box["state"])
    shim, out, env = _shim_box(box)
    other = box["tmp"] / "elsewhere"
    other.mkdir()
    args = ["commit", "-m", "two words\nand a line", "--", "a b.txt"]
    r = _run(shim, args, other, env, stdin="patch-bytes")
    assert r.returncode == 7 and json.loads(out.read_text()) == {"argv": args, "stdin": "patch-bytes"}
    out.unlink()
    r = _run(shim, ["log", "-1", "--format=%H %s"], box["live"], env)
    assert r.returncode == 7 and json.loads(out.read_text())["argv"] == ["log", "-1", "--format=%H %s"]
    out.unlink()
    r = _run(shim, ["grep", "-n", "x"], box["live"], env)
    assert r.returncode == 2 and not out.exists() and "D-S7CORE40-13" in r.stderr
    r = _run(shim, ["-C", str(box["live"]), "diff"], other, env)
    assert r.returncode == 2 and not out.exists()


# ── LG-9 · a guard that breaks lets git run (fail open) ────────────────────────
def test_LG9_broken_guard_fails_open(box):
    fire(box["state"])
    shim, out, env = _shim_box(box, guard_src="raise RuntimeError('broken guard')\n")
    r = _run(shim, ["grep", "-n", "x"], box["live"], env)
    assert r.returncode == 7 and json.loads(out.read_text())["argv"] == ["grep", "-n", "x"]


# ── LG-10 · install / uninstall touch only the guard's own link; status and census read ─
def test_LG10_install_uninstall_status_census(box, monkeypatch, capsys):
    b = box["tmp"] / "homebin"
    assert g.main(["install", "--bin", str(b)]) == 0
    t = b / "git"
    assert t.is_symlink() and os.path.realpath(str(t)) == os.path.realpath(str(g.SHIM))
    assert g.main(["install", "--bin", str(b)]) == 0
    assert g.main(["uninstall", "--bin", str(b)]) == 0 and not t.exists()
    assert g.main(["uninstall", "--bin", str(b)]) == 0
    t.write_text("#!/bin/sh\necho mine\n")
    assert g.main(["install", "--bin", str(b)]) == 1 and t.read_text() == "#!/bin/sh\necho mine\n"
    assert g.main(["uninstall", "--bin", str(b)]) == 1 and t.exists()
    monkeypatch.setenv("LIVE_GIT_GUARD_STATE_DIR", str(box["state"]))
    monkeypatch.setenv("LIVE_GIT_GUARD_LOG", str(box["log"]))
    fire(box["state"])
    capsys.readouterr()
    assert g.main(["status", "--bin", str(b)]) == 0
    s = capsys.readouterr().out
    assert "not installed" in s and ROUTE in s and "switch on" in s
    box["log"].write_text("\n".join(json.dumps(r) for r in [
        {"at": "2026-12-17T10:00:00-05:00", "verdict": "refused", "command": "grep", "argv": ["grep", "x"], "cwd": "/l", "route": ROUTE},
        {"at": "2026-12-17T11:00:00-05:00", "verdict": "refused", "command": "grep", "argv": ["grep", "y"], "cwd": "/l", "route": ROUTE},
        {"at": "2026-12-17T12:00:00-05:00", "verdict": "bypassed", "command": "diff", "argv": ["diff"], "cwd": "/l", "route": ROUTE},
    ]) + "\nnot json\n")
    assert g.main(["census"]) == 0
    c = capsys.readouterr().out
    assert "refused 2 · bypassed 1" in c and "refused git grep: 2" in c and "git grep y" in c
    assert g.main(["census", "--since", "2026-12-17T10:30"]) == 0
    assert "refused 1 · bypassed 1" in capsys.readouterr().out
