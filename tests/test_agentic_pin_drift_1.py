# filename: tests/test_agentic_pin_drift_1.py
"""AGENTIC-PIN-DRIFT-1 · AGENTIC-PIN-AFTER-MERGE-1 · AGENTIC-PIN-STATUS-1 (SCA-PIPE-AFTERMERGE-REDEPLOY-MISSED-1; RA-3).

The agentic daemon runs from a pinned tree named by its launcher's `cd …/sca-agentic/<sha>` line. After a merge of its
repo the queue daemon says whether that pin is behind a commit touching the code the daemon loads (the relative-import
closure of src/daemon/agentic-daemon.ts), and `status` shows it until a redeploy changes the pin.
  AD-1  pinned_sha reads the launcher's cd line; None for no line / no file
  AD-2  import_specs: relative specifiers only (from / export-from / side-effect / dynamic / require, multi-line)
  AD-3  candidates: TS resolution order; `./x.js` also names `./x.ts`
  AD-4  closure follows relative imports at a ref (index files, .js→.ts), skips packages, trees and unreached files
  AD-5  closure reads the committed tree, never the working tree
  AD-6  check: current when later commits touch only unreached files; behind (count, list, target) when one touches
        a reached file; summary names the deploy command and the target sha
  AD-7  check: not-checked (never raises) for a missing launcher, an unknown pin, an absent entry
  AD-8  agentic_pin.py runs only read-only git (rev-parse, cat-file, log) — allowed under a live route
  AD-9  CLI exit 0 current · 3 behind · 2 not checked
  AD-10 daemon: a merged route of the agentic repo → one 🤖 line, entry["agentic_pin"], one event; the next brief still
        fires, no pause
  AD-11 daemon: another repo, a red route, or ORCH_AGENTIC_PIN_CHECK=off → no check, no line, no event
  AD-12 status: the last event's segment shows only while behind and not stale; a changed launcher pin marks it stale
"""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentic_pin  # noqa: E402
from tests.test_queue_park_red import PRODUCT, Q, git, queue_daemon  # noqa: E402,F401

ROOT = Path(__file__).resolve().parents[1]
ENTRY = agentic_pin.ENTRY


def write(repo: Path, rel: str, text: str) -> None:
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def commit(repo: Path, msg: str) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


def seed(repo: Path) -> str:
    """entry → ../lib/a (a.ts) → ./b (b/index.ts) → ./c.js (c.ts); unreached.ts is not imported."""
    write(repo, ENTRY, "import { a } from '../lib/a';\nimport {\n  x,\n} from '@medplum/core';\nexport const e = a;\n")
    write(repo, "src/lib/a.ts", "export { b } from './b';\nexport const a = 1;\n")
    write(repo, "src/lib/b/index.ts", "import './c.js';\nexport const b = 2;\n")
    write(repo, "src/lib/b/c.ts", "export const c = 3;\n")
    write(repo, "src/lib/unreached.ts", "export const u = 4;\n")
    return commit(repo, "seed daemon code")


def launcher(path: Path, sha: str) -> Path:
    path.write_text(f"#!/usr/bin/env bash\nset -euo pipefail\ncd /home/x/sca-agentic/{sha}\nexec npx tsx {ENTRY}\n")
    return path


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "cmp"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.name", "t")
    git(r, "config", "user.email", "t@t")
    return r


def test_ad1_pinned_sha(tmp_path):
    assert agentic_pin.pinned_sha(launcher(tmp_path / "l.sh", "311944c5")) == "311944c5"
    (tmp_path / "n.sh").write_text("#!/bin/bash\ncd /home/x/elsewhere\n")
    assert agentic_pin.pinned_sha(tmp_path / "n.sh") is None
    assert agentic_pin.pinned_sha(tmp_path / "missing.sh") is None


def test_ad2_import_specs_relative_only():
    text = ("import a from './a';\nimport type { T } from \"../t\";\nexport * from './e';\nimport './side';\n"
            "const m = await import('./dyn');\nconst r = require('./req');\nimport {\n  q,\n} from './multi';\n"
            "import { MedplumClient } from '@medplum/core';\nimport { x } from 'node:url';\n")
    assert agentic_pin.import_specs(text) == ["./a", "../t", "./e", "./multi", "./side", "./dyn", "./req"]


def test_ad3_candidates():
    c = agentic_pin.candidates("src/daemon/d.ts", "../lib/x")
    assert c[:2] == ["src/lib/x.ts", "src/lib/x.tsx"] and "src/lib/x/index.ts" in c
    j = agentic_pin.candidates("src/a/b.ts", "./c.js")
    assert j[:3] == ["src/a/c.js", "src/a/c.ts", "src/a/c.tsx"]


def test_ad4_closure_follows_relative_imports(repo):
    sha = seed(repo)
    assert agentic_pin.closure(repo, sha) == {ENTRY, "src/lib/a.ts", "src/lib/b/index.ts", "src/lib/b/c.ts"}


def test_ad5_closure_reads_the_committed_tree(repo):
    sha = seed(repo)
    write(repo, "src/lib/a.ts", "import './unreached';\nexport const a = 1;\n")   # not committed
    assert "src/lib/unreached.ts" not in agentic_pin.closure(repo, sha)


def test_ad6_current_then_behind(repo, tmp_path):
    pin = seed(repo)
    lau = launcher(tmp_path / "l.sh", pin[:8])
    write(repo, "src/lib/unreached.ts", "export const u = 5;\n")
    commit(repo, "unrelated change")
    rec = agentic_pin.check(repo, lau)
    assert rec["state"] == "current" and rec["behind_n"] == 0 and rec["files_n"] == 4, rec
    assert agentic_pin.summary(rec).startswith(f"pinned {pin[:8]} — current")
    write(repo, "src/lib/b/c.ts", "export const c = 30;\n")
    head = commit(repo, "DAEMON-CODE-1 change c")
    rec = agentic_pin.check(repo, lau)
    assert rec["state"] == "behind" and rec["behind_n"] == 1 and rec["target_sha"] == head, rec
    assert rec["behind"] == [{"sha": head, "subject": "DAEMON-CODE-1 change c"}]
    s = agentic_pin.summary(rec)
    assert s.startswith(f"⚠ BEHIND: pinned {pin[:8]}; 1 commit(s) on main") and \
        s.endswith(f"{agentic_pin.DEPLOY_CMD} {head[:8]}"), s


def test_ad7_not_checked_never_raises(repo, tmp_path):
    pin = seed(repo)
    assert agentic_pin.check(repo, tmp_path / "none.sh")["state"] == "not-checked"
    rec = agentic_pin.check(repo, launcher(tmp_path / "l.sh", "deadbeef"))
    assert rec["state"] == "not-checked" and "not a commit" in rec["reason"]
    rec = agentic_pin.check(repo, launcher(tmp_path / "l2.sh", pin[:8]), entry="src/daemon/nope.ts")
    assert rec["state"] == "not-checked" and agentic_pin.summary(rec).startswith("not checked — ")
    rec = agentic_pin.check(tmp_path / "not-a-repo", launcher(tmp_path / "l3.sh", pin[:8]))
    assert rec["state"] == "not-checked"


def test_ad8_read_only_git_only():
    src = (ROOT / "agentic_pin.py").read_text()
    used = set(re.findall(r'_git\(\s*repo\s*,\s*\[\s*"([a-z-]+)"', src))
    assert used and used <= {"rev-parse", "cat-file", "log"}, used


def test_ad9_cli_exit_codes(repo, tmp_path, capsys):
    pin = seed(repo)
    lau = launcher(tmp_path / "l.sh", pin)
    assert agentic_pin.main(["--repo", str(repo), "--launcher", str(lau)]) == 0
    write(repo, "src/lib/a.ts", "export const a = 9;\n")
    commit(repo, "touch a")
    assert agentic_pin.main(["--repo", str(repo), "--launcher", str(lau)]) == 3
    assert agentic_pin.main(["--repo", str(repo), "--launcher", str(tmp_path / "none.sh")]) == 2
    assert "not checked" in capsys.readouterr().out


class A(Q):
    """The real run_loop; a passing route merges a branch that edits a file the agentic entry reaches."""

    def __init__(self, tmp_path, monkeypatch):
        super().__init__(tmp_path, monkeypatch)
        self.pin = seed(self.repo)
        self.lau = launcher(tmp_path / "agentic.sh", self.pin)
        monkeypatch.setenv(agentic_pin.ENV_REPO, "cmp")
        monkeypatch.setenv(agentic_pin.ENV_LAUNCHER, str(self.lau))
        monkeypatch.delenv(agentic_pin.ENV_OFF, raising=False)
        self.d._run_route = self._merging_route

    def _merging_route(self, cmd, batch_name, log_path):
        code = self._route(cmd, batch_name, log_path)
        stem = Path(batch_name).stem
        if code == 0:
            git(self.repo, "checkout", "-q", "-b", f"orch-mp-{stem}", "main")
            write(self.repo, "src/lib/a.ts", f"export const a = '{stem}';\n")
            commit(self.repo, f"route {stem}")
            git(self.repo, "checkout", "-q", "main")
            git(self.repo, "merge", "-q", "--no-ff", f"orch-mp-{stem}", "-m", f"fix: {stem}")
            with open(log_path, "a") as f:
                f.write(f"🔀 Merged orch-mp-{stem} → main (fix: {stem})\n🏁 FINAL STATUS: passed | gate: PASS\n")
        return code

    def events(self):
        f = queue_daemon.agentic_pin_events_file()
        return [json.loads(l) for l in f.read_text().splitlines()] if f.exists() else []


@pytest.fixture
def a(tmp_path, monkeypatch):
    return A(tmp_path, monkeypatch)


def test_ad10_a_merge_of_the_agentic_repo_is_checked(a, capsys):
    a.brief("901-x-1", ["src/lib/a.ts"])
    a.brief("902-y-1", ["src/lib/a.ts"])
    d = a.run()
    assert a.fired == ["901-x-1.md", "902-y-1.md"] and d.status != "paused"
    said = d.completed[0]["agentic_pin"]
    # the route's commit; its --no-ff merge commit is TREESAME to the route side and is not counted
    assert said.startswith(f"⚠ BEHIND: pinned {a.pin[:8]}; 1 commit(s) on main"), said
    assert d.completed[1]["agentic_pin"].startswith(f"⚠ BEHIND: pinned {a.pin[:8]}; 2 commit(s) on main")
    out = capsys.readouterr().out
    assert f"🤖 agentic pin: 901-x-1.md: ⚠ BEHIND: pinned {a.pin[:8]}" in out
    e = a.events()
    assert [x["route"] for x in e] == ["901-x-1.md", "902-y-1.md"] and e[0]["state"] == "behind" and e[0]["repo"] == "cmp"


def test_ad11_other_repo_red_or_off_is_not_checked(a, monkeypatch, capsys):
    a.brief("911-o-1", ["src/lib/a.ts"], repo="other")
    a.brief("912-r-1", ["src/lib/a.ts"])
    a.script["912-r-1.md"] = PRODUCT
    a.run()
    assert a.events() == [] and "🤖 agentic pin" not in capsys.readouterr().out
    monkeypatch.setenv(agentic_pin.ENV_OFF, "off")
    a.d.status = "running"
    a.brief("913-z-1", ["src/lib/a.ts"])
    d = a.run()
    assert a.events() == [] and "agentic_pin" not in d.completed[-1]


def test_ad12_status_segment_and_staleness(a, capsys):
    assert queue_daemon.agentic_pin_last() is None and queue_daemon.agentic_pin_line(None) == ""
    a.brief("921-x-1", ["src/lib/a.ts"])
    a.run()
    rec = queue_daemon.agentic_pin_last()
    assert rec["state"] == "behind" and rec["stale"] is False
    seg = queue_daemon.agentic_pin_line(rec)
    assert seg.startswith(f"🤖 agentic daemon BEHIND: pinned {a.pin[:8]}, 1 commit(s)") and \
        seg.endswith(f"{agentic_pin.DEPLOY_CMD} {rec['target_sha'][:8]}"), seg
    launcher(a.lau, rec["target_sha"])                       # Gemma redeployed: the launcher names a new pin
    rec2 = queue_daemon.agentic_pin_last()
    assert rec2["stale"] is True and queue_daemon.agentic_pin_line(rec2) == ""
    assert queue_daemon.agentic_pin_line({**rec, "state": "current"}) == ""
