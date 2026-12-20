"""[DEPLOY-TREE-COLLISION-1] + [PILOT-REFRESH-AGENTIC-CHAIN-1] scripts/pilot_refresh.py — the pilot's daemon tree
<daemon_trees_dir>/<sha> is only ever one pilot-refresh built (marked .pilot-refresh-daemon-tree); a dir it did not
build, a git worktree (deploy-agentic's) or the dir the DEV agentic daemon's launcher runs from is refused, never
reused; and after a PASS the report says how far the dev daemon's launcher pin is behind clinical-mp main (read-only).
Measured S7-CORE-91 05:42-06:41 ET: the pilot refresh and deploy-agentic.sh shared ~/sca-agentic/c94588ce and the dev
daemon crash-looped ~1 h. Reuses test_pilot_refresh_1's tmp_path lab and FakeHost — never the live pilot or launcher.

  TC-1 an existing <sha> dir that is a git worktree (deploy-agentic's) → BUILD FAILED, nothing built or restarted
  TC-2 an existing <sha> dir pilot-refresh did not build (no marker, node_modules not the pilot tree's) → refused
  TC-3 a fresh build marks its daemon tree; a pre-marker tree (node_modules -> the pilot tree's) is still its own
  TC-4 switch refuses a daemon tree the dev launcher runs from: units untouched, nothing restarted
  TC-5 after a PASS the report names the dev pin's drift (N behind main, redeploy command), launcher unchanged
  TC-6 no launcher / a git read failing → the run still PASSes, drift "unreadable"
"""
import json

from tests.test_pilot_refresh_1 import NEW, OLD, FakeHost, builds, lab, pr, run, state, systemctl_calls  # noqa: F401


class DriftHost(FakeHost):
    """FakeHost that also answers `git rev-list --count` (the drift read)."""

    def __init__(self, lab, behind="3", **kw):
        super().__init__(lab, **kw)
        self.behind = behind

    def run(self, argv, cwd=None, env=None, timeout=None, stdout=None):
        if argv[0] == "git" and "rev-list" in argv:
            self.calls.append(list(argv))
            import subprocess
            return subprocess.CompletedProcess(argv, 0, self.behind + "\n", None)
        return super().run(argv, cwd=cwd, env=env, timeout=timeout, stdout=stdout)


def launcher(lab, target):
    p = lab["tmp"] / "bin" / "spectricom-agentic-daemon.sh"
    p.parent.mkdir(exist_ok=True)
    p.write_text(f"#!/bin/bash\ncd {target}\nexec npx tsx src/daemon/agentic-daemon.ts\n")
    lab["cfg"]["agentic_launcher"] = str(p)
    return p


def test_tc1_worktree_dir_refused(lab):
    launcher(lab, lab["dtrees"] / f"dev-{OLD}")
    a = lab["dtrees"] / NEW
    (a / "src" / "daemon").mkdir(parents=True)
    (a / ".git").write_text("gitdir: /x/.git/worktrees/b\n")
    (a / "node_modules").symlink_to(lab["repo"])
    h = FakeHost(lab)
    assert run(lab, h, "run") == 1
    last = state(lab)["last"]
    assert last["outcome"] == "BUILD FAILED" and "git worktree" in last["detail"]
    assert not builds(h) and not systemctl_calls(h)
    assert not (lab["trees"] / f"pilot-{NEW}").exists() and (a / ".git").exists()
    assert pr.current_sha(lab["cfg"]) == OLD


def test_tc2_foreign_dir_refused(lab):
    launcher(lab, lab["dtrees"] / f"dev-{OLD}")
    (lab["dtrees"] / NEW / "src").mkdir(parents=True)
    h = FakeHost(lab)
    assert run(lab, h, "run") == 1
    assert "did not build it" in state(lab)["last"]["detail"]
    assert not builds(h) and not systemctl_calls(h)


def test_tc3_build_marks_its_tree_and_legacy_tree_is_its_own(lab):
    launcher(lab, lab["dtrees"] / f"dev-{OLD}")
    assert run(lab, DriftHost(lab), "build", "--sha", NEW) == 0
    a = lab["dtrees"] / NEW
    assert json.loads((a / pr.DAEMON_TREE_MARKER).read_text())["sha"] == NEW
    assert pr.daemon_tree_problem(lab["cfg"], NEW) is None
    (a / pr.DAEMON_TREE_MARKER).unlink()                     # a tree built before the marker existed
    assert pr.daemon_tree_problem(lab["cfg"], NEW) is None   # node_modules -> the pilot tree's: still its own
    (a / "node_modules").unlink()
    (a / "node_modules").symlink_to(lab["repo"])
    assert "did not build it" in pr.daemon_tree_problem(lab["cfg"], NEW)


def test_tc4_switch_refuses_the_dev_launchers_tree(lab):
    launcher(lab, lab["dtrees"] / f"dev-{OLD}")
    h = DriftHost(lab)
    assert run(lab, h, "build", "--sha", NEW) == 0
    lp = launcher(lab, lab["dtrees"] / NEW)                   # the dev daemon was pointed at the pilot's tree
    before = {p.name: p.read_text() for p in lab["units"].iterdir()}
    assert run(lab, h, "switch", "--sha", NEW) == 1
    assert {p.name: p.read_text() for p in lab["units"].iterdir()} == before
    assert not systemctl_calls(h) and pr.current_sha(lab["cfg"]) == OLD
    assert "dev agentic daemon's tree" in pr.daemon_tree_problem(lab["cfg"], NEW)
    assert lp.read_text().count(str(lab["dtrees"] / NEW)) == 1


def test_tc5_pass_reports_dev_pin_drift(lab, capsys):
    lp = launcher(lab, lab["dtrees"] / f"dev-{OLD}")
    before = lp.read_text()
    h = DriftHost(lab, behind="3")
    assert run(lab, h, "run") == 0
    last = state(lab)["last"]
    assert last["outcome"] == "PASS"
    assert last["agentic"]["behind"] == 3 and last["agentic"]["pin_sha"] == OLD and last["agentic"]["main_sha"] == NEW
    out = capsys.readouterr().out
    assert "3 commit(s) behind clinical-mp main" in out and f"deploy_agentic.py deploy {NEW[:8]}" in out
    assert lp.read_text() == before
    assert not [c for c in systemctl_calls(h) if "spectricom-agentic-daemon" in " ".join(c)]


def test_tc6_drift_unreadable_never_fails_the_run(lab):
    lab["cfg"]["agentic_launcher"] = str(lab["tmp"] / "no-such-launcher.sh")
    assert run(lab, FakeHost(lab), "run") == 0
    last = state(lab)["last"]
    assert last["outcome"] == "PASS" and last["agentic"]["behind"] is None and "unreadable" in last["agentic"]["words"]
    launcher(lab, lab["dtrees"] / f"dev-{OLD}")                # FakeHost has no rev-list: the git read raises
    got = pr.agentic_chain(lab["cfg"], FakeHost(lab), lambda msg: None)
    assert got["behind"] is None and "unreadable" in got["words"]
