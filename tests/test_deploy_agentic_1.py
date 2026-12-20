"""[DEPLOY-AGENTIC-SCRIPT-1] scripts/deploy_agentic.py — deploy the DEV agentic daemon at a clinical-mp sha in its own
dev-<sha> worktree; .env + node_modules linked and verified before the launcher is repointed; restart; `active` within
wait_s and a quiet settle, else the previous launcher pin is put back. Everything runs in tmp_path with a fake Host
(no git, no systemctl, no journal) — never the live launcher, unit, trees or clinical-mp checkout.

  DA-1 happy path: worktree dev-<full sha>, links made, launcher repointed, backup <launcher>.<prev>, one restart, PASS
  DA-2 the repo's .env is missing → STOP 4 before the launcher is touched: no backup, no restart
  DA-3 never `active` within wait_s → the previous pin is restored and restarted → exit 3 (RESTORED)
  DA-4 a crash loop (`active`, then NRestarts climbs in the settle) → restored → exit 3
  DA-5 never reuses a dir it did not make: dev-<sha> at another HEAD, or carrying the pilot daemon-tree marker → STOP 4;
       the pilot's <trees_dir>/<sha> tree beside it is never touched (S7-CORE-91 05:42 ET)
  DA-6 deploy --dry-run writes nothing and restarts nothing
  DA-7 pin_drift: the launcher pin (dev-<sha> or legacy <short>) vs main — commits behind; unreadable → None, no raise
  DA-8 the launcher already names the tree → exit 0, nothing restarted (--force restarts)
"""
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import deploy_agentic as da  # noqa: E402
except ImportError:              # RED on a tree without the script: every case fails by name, not one collection error
    class _Missing:
        def __getattr__(self, name):
            raise AssertionError("scripts/deploy_agentic.py is missing")
    da = _Missing()

PREV = "1" * 40
FULL = "c" * 40
MAIN = "d" * 40
OTHER = "e" * 40


@pytest.fixture
def lab(tmp_path, monkeypatch):
    orch = tmp_path / "orch"
    (orch / "state").mkdir(parents=True)
    monkeypatch.setattr(da, "ORCH_DIR", orch)
    repo, trees = tmp_path / "clinical-mp", tmp_path / "sca-agentic"
    (repo / "node_modules").mkdir(parents=True)
    (repo / ".env").write_text("SECRET=never-printed\n")
    (trees / f"dev-{PREV}").mkdir(parents=True)
    launcher = tmp_path / "bin" / "spectricom-agentic-daemon.sh"
    launcher.parent.mkdir()
    launcher.write_text(f"#!/bin/bash\nset -a\ncd {trees}/dev-{PREV}\nsource .env\nexec npx tsx "
                        f"src/daemon/agentic-daemon.ts\n")
    p2 = tmp_path / "p2-daemon.sh"
    p2.write_text(f"#!/bin/bash\ncd {trees}/{FULL}\n")
    cfg = da.config({"repo": str(repo), "trees_dir": str(trees), "launcher": str(launcher),
                     "pilot_daemon_script": str(p2), "wait_s": 6, "settle_s": 4, "poll_s": 2})
    return {"repo": repo, "trees": trees, "launcher": launcher, "cfg": cfg, "orch": orch, "tmp": tmp_path}


class FakeHost:
    """git (rev-parse / worktree add / HEAD / rev-list), systemctl and journalctl. The unit runs whatever tree the
    launcher named at its last restart; `bad` trees never come up (`activating`) or crash-loop (NRestarts climbs)."""

    def __init__(self, lab, mode="ok", behind="4"):
        self.lab, self.mode, self.behind = lab, mode, behind
        self.calls, self.heads, self.running, self.nrestarts = [], {}, None, 0

    def run(self, argv, cwd=None, env=None, timeout=None, stdout=None):
        self.calls.append(list(argv))
        ok = lambda out="", rc=0: subprocess.CompletedProcess(argv, rc, out, None)   # noqa: E731
        if argv[0] == "git" and argv[3:5] == ["rev-parse", "--verify"]:
            ref = argv[5].split("^")[0]
            table = {"main": MAIN, FULL[:8]: FULL, PREV[:8]: PREV}
            full = table.get(ref) or (ref if len(ref) == 40 else None)
            return ok(full + "\n") if full else ok("", 128)
        if argv[0] == "git" and argv[3:5] == ["worktree", "add"]:
            d = Path(argv[6])
            (d / "src" / "daemon").mkdir(parents=True)
            (d / "src" / "daemon" / "agentic-daemon.ts").write_text("//")
            (d / ".git").write_text("gitdir: x\n")
            self.heads[str(d)] = argv[7]
            return ok()
        if argv[0] == "git" and argv[3:] == ["rev-parse", "HEAD"]:
            h = self.heads.get(argv[2])
            return ok(h + "\n") if h else ok("", 128)
        if argv[0] == "git" and argv[3:5] == ["rev-list", "--count"]:
            return ok(self.behind + "\n")
        if argv[:3] == ["systemctl", "--user", "restart"]:
            self.running = da.cd_path(self.lab["launcher"])
            return ok()
        if argv[:3] == ["systemctl", "--user", "is-active"]:
            bad = self.running is not None and self.running.name == f"dev-{FULL}"
            return ok("activating\n" if bad and self.mode == "never" else "active\n")
        if argv[:3] == ["systemctl", "--user", "show"]:
            if self.running is not None and self.running.name == f"dev-{FULL}" and self.mode == "loop":
                self.nrestarts += 1
            return ok(f"{self.nrestarts}\n")
        if argv[0] == "journalctl":
            return ok("[agentic-daemon] Cycle: 0\n")
        raise AssertionError(f"unexpected command {argv}")

    def sleep(self, s):
        pass

    def now(self):
        return datetime(2026, 12, 20, 7, 0, 0)


def restarts(h):
    return [c for c in h.calls if c[:3] == ["systemctl", "--user", "restart"]]


def pin(lab):
    return da.cd_path(lab["launcher"])


def test_da1_happy_path(lab, capsys):
    h = FakeHost(lab)
    assert da.main(["deploy", FULL[:8]], host=h, cfg=lab["cfg"]) == 0
    d = lab["trees"] / f"dev-{FULL}"
    assert pin(lab) == d
    assert (d / ".env").is_symlink() and (d / "node_modules").is_symlink()
    backup = lab["launcher"].with_name(f"{lab['launcher'].name}.dev-{PREV}")
    assert da.cd_path(backup) == lab["trees"] / f"dev-{PREV}"
    assert len(restarts(h)) == 1 and restarts(h)[0][3] == "spectricom-agentic-daemon.service"
    st = json.loads((lab["orch"] / "state" / "deploy-agentic.json").read_text())
    assert st["last"]["outcome"] == "PASS" and st["last"]["to"] == FULL
    out = capsys.readouterr().out
    assert "PASS" in out and "never-printed" not in out


def test_da2_env_missing_stops_before_repoint(lab):
    (lab["repo"] / ".env").unlink()
    before = lab["launcher"].read_text()
    h = FakeHost(lab)
    assert da.main(["deploy", FULL], host=h, cfg=lab["cfg"]) == da.EXIT_STOP
    assert lab["launcher"].read_text() == before
    assert not restarts(h)
    assert not list(lab["launcher"].parent.glob("*.dev-*"))


def test_da3_not_active_restores_previous_pin(lab):
    h = FakeHost(lab, mode="never")
    assert da.main(["deploy", FULL], host=h, cfg=lab["cfg"]) == da.EXIT_RESTORED
    assert pin(lab) == lab["trees"] / f"dev-{PREV}"
    assert len(restarts(h)) == 2
    st = json.loads((lab["orch"] / "state" / "deploy-agentic.json").read_text())
    assert st["last"]["outcome"] == "RESTORED"


def test_da4_crash_loop_in_settle_restores(lab):
    h = FakeHost(lab, mode="loop")
    assert da.main(["deploy", FULL], host=h, cfg=lab["cfg"]) == da.EXIT_RESTORED
    assert pin(lab) == lab["trees"] / f"dev-{PREV}"
    assert len(restarts(h)) == 2


def test_da5_never_reuses_a_dir_it_did_not_make(lab):
    before = lab["launcher"].read_text()
    pilot_tree = lab["trees"] / FULL                       # the pilot refresh's own daemon tree, same sha
    (pilot_tree / "src" / "daemon").mkdir(parents=True)
    (pilot_tree / "node_modules").mkdir()
    d = lab["trees"] / f"dev-{FULL}"
    d.mkdir()
    h = FakeHost(lab)
    h.heads[str(d)] = OTHER                                # a dev- dir at another sha
    assert da.main(["deploy", FULL], host=h, cfg=lab["cfg"]) == da.EXIT_STOP
    h.heads.pop(str(d))
    (d / da.PILOT_TREE_MARKER).write_text(json.dumps({"sha": FULL}))
    assert da.main(["deploy", FULL], host=h, cfg=lab["cfg"]) == da.EXIT_STOP
    assert lab["launcher"].read_text() == before and not restarts(h)
    assert not (pilot_tree / ".env").exists() and not (pilot_tree / ".env").is_symlink()
    assert da.tree_problem(lab["cfg"], pilot_tree, FULL, h)          # a bare <sha> dir is never the dev tree


def test_da6_dry_run_writes_nothing(lab):
    before = lab["launcher"].read_text()
    h = FakeHost(lab)
    assert da.main(["deploy", FULL, "--dry-run"], host=h, cfg=lab["cfg"]) == 0
    assert lab["launcher"].read_text() == before
    assert not (lab["trees"] / f"dev-{FULL}").exists()
    assert not [c for c in h.calls if c[0] == "systemctl" or "worktree" in c]
    assert not (lab["orch"] / "state" / "deploy-agentic.json").exists()


def test_da7_pin_drift(lab):
    h = FakeHost(lab, behind="4")
    d = da.pin_drift(str(lab["repo"]), str(lab["launcher"]), h)
    assert d["pin_sha"] == PREV and d["main_sha"] == MAIN and d["behind"] == 4
    assert "4 commit(s) behind" in d["words"] and "deploy_agentic.py deploy" in d["words"]
    lab["launcher"].write_text(f"cd {lab['trees']}/{PREV[:8]}\n")           # a legacy short pin
    assert da.pin_drift(str(lab["repo"]), str(lab["launcher"]), FakeHost(lab, behind="0"))["behind"] == 0
    gone = da.pin_drift(str(lab["repo"]), str(lab["tmp"] / "no-launcher.sh"), h)
    assert gone["behind"] is None and "unreadable" in gone["words"]
    writes = [c for c in h.calls if c[0] == "systemctl" or "worktree" in c]
    assert not writes


def test_da8_already_pinned(lab):
    h = FakeHost(lab)
    assert da.main(["deploy", FULL], host=h, cfg=lab["cfg"]) == 0
    h2 = FakeHost(lab)
    h2.heads[str(lab["trees"] / f"dev-{FULL}")] = FULL
    assert da.main(["deploy", FULL], host=h2, cfg=lab["cfg"]) == 0
    assert not restarts(h2)
    assert da.main(["deploy", FULL, "--force"], host=h2, cfg=lab["cfg"]) == 0
    assert len(restarts(h2)) == 1
