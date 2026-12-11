# filename: tests/test_auto_push_after_merge_1.py
"""AUTO-PUSH-AFTER-MERGE-1 (H-1; George 2026-12-10 23:49 ET "h1,4 ok") — the daemon pushes the merge target right after a
verified merge, checks ls-remote, writes logs/push-events.ndjson, and never stops the queue on a failed push.

The daemon runs its real run_loop over the scratch queue of tests/test_queue_park_red.py; passing routes really merge
(as tests/test_kanban_auto_close_1.py does) and the repo's origin is a bare repo under tmp_path.
  AP-1  a merged route is pushed: origin's main == local main; the entry and one ok event say so
  AP-2  a red route, or exit 0 with nothing merged → nothing pushed, no event
  AP-3  a push that fails (origin unreachable) → one FAILED line and an ok=false event; the next brief still fires, no pause
  AP-4  ORCH_AUTO_PUSH=off, or a repo without `auto_push: true` → nothing pushed
  AP-5  never a force push: origin moved on (diverged) → the push is refused, origin's main is left as it was
  AP-6  the real config turns it on for clinical-mp and orchestrator only
"""
import json
from pathlib import Path

import pytest
import yaml

from tests.test_queue_park_red import PRODUCT, Q, git, queue_daemon  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]


class P(Q):
    def __init__(self, tmp_path, monkeypatch):
        super().__init__(tmp_path, monkeypatch)
        self.origin = tmp_path / "origin.git"
        git(tmp_path, "init", "-q", "--bare", "-b", "main", str(self.origin))
        git(self.repo, "remote", "add", "origin", str(self.origin))
        git(self.repo, "push", "-q", "origin", "main")
        cfg = yaml.safe_load(self.cfg.read_text())
        cfg["repos"]["cmp"].update(auto_push=True, remote="origin")
        self.cfg.write_text(yaml.safe_dump(cfg))
        monkeypatch.delenv(queue_daemon.AUTO_PUSH_ENV, raising=False)
        self.merge = True
        self.d._run_route = self._merging_route

    def _merging_route(self, cmd, batch_name, log_path):
        code = self._route(cmd, batch_name, log_path)
        stem = Path(batch_name).stem
        if code == 0 and self.merge:
            git(self.repo, "checkout", "-q", "-b", f"orch-mp-{stem}", "main")
            git(self.repo, "commit", "-q", "--allow-empty", "-m", f"route {stem}")
            git(self.repo, "checkout", "-q", "main")
            git(self.repo, "merge", "-q", "--no-ff", f"orch-mp-{stem}", "-m", f"fix: {stem}")
            with open(log_path, "a") as f:
                f.write(f"🔀 Merged orch-mp-{stem} → main (fix: {stem})\n🏁 FINAL STATUS: passed | gate: PASS\n")
        return code

    def origin_main(self):
        return git(self.origin, "rev-parse", "refs/heads/main")

    def events(self):
        f = queue_daemon.push_events_file()
        return [json.loads(l) for l in f.read_text().splitlines()] if f.exists() else []


@pytest.fixture
def p(tmp_path, monkeypatch):
    return P(tmp_path, monkeypatch)


def test_ap1_a_merged_route_is_pushed_and_checked(p, capsys):
    p.brief("801-x-1", ["src/a.ts"])
    d = p.run()
    sha = git(p.repo, "rev-parse", "main")
    assert p.origin_main() == sha
    said = d.completed[-1]["push"]
    assert said.startswith(f"pushed cmp refs/heads/main {sha[:8]} to origin (ls-remote equals local)"), said
    (e,) = p.events()
    assert e["ok"] is True and e["sha"] == sha and e["remote_sha"] == sha and e["route"] == "801-x-1.md" and e["repo"] == "cmp"
    assert "⬆ push: 801-x-1.md: pushed cmp" in capsys.readouterr().out


def test_ap2_red_or_nothing_merged_pushes_nothing(p):
    before = p.origin_main()
    p.brief("802-red-1", ["src/a.ts"])
    p.script["802-red-1.md"] = PRODUCT
    p.run()
    assert p.origin_main() == before and p.events() == []
    p.d.status = "running"
    p.merge = False
    p.brief("803-nomerge-1", ["src/b.ts"])
    d = p.run()
    assert p.origin_main() == before and p.events() == []
    assert d.completed[-1]["push"].startswith("not pushed — the route's log says")


def test_ap3_a_failed_push_is_one_line_and_the_queue_goes_on(p):
    git(p.repo, "remote", "set-url", "origin", str(p.tmp / "no-such-origin.git"))
    p.brief("804-a-1", ["src/a.ts"])
    p.brief("805-b-1", ["src/b.ts"])
    d = p.run()
    assert p.fired == ["804-a-1.md", "805-b-1.md"] and d.paused_reason is None
    said = d.completed[0]["push"]
    assert said.startswith("push FAILED cmp") and "the queue goes on" in said, said
    assert [e["ok"] for e in p.events()] == [False, False] and p.events()[0]["reason"].startswith("push exit ")


def test_ap4_switch_off_or_repo_not_opted_in(p, monkeypatch):
    before = p.origin_main()
    monkeypatch.setenv(queue_daemon.AUTO_PUSH_ENV, "off")
    p.brief("806-off-1", ["src/a.ts"])
    d = p.run()
    assert p.origin_main() == before and p.events() == [] and d.completed[-1]["push"].startswith("auto-push off")
    monkeypatch.delenv(queue_daemon.AUTO_PUSH_ENV)
    p.d.status = "running"
    p.brief("807-other-1", ["src/c.ts"], repo="other")
    d = p.run()
    assert p.events() == [] and "has no `auto_push: true`" in d.completed[-1]["push"]


def test_ap5_never_a_force_push(p, tmp_path):
    other = tmp_path / "other-clone"
    git(tmp_path, "clone", "-q", str(p.origin), str(other))
    git(other, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "someone else")
    git(other, "push", "-q", "origin", "main")
    theirs = p.origin_main()
    p.brief("808-diverged-1", ["src/a.ts"])
    d = p.run()
    assert p.origin_main() == theirs                      # not overwritten
    assert d.completed[-1]["push"].startswith("push FAILED cmp") and p.events()[-1]["ok"] is False


def test_ap6_the_real_config_opts_in_clinical_mp_and_orchestrator_only():
    repos = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text(encoding="utf-8"))["repos"]
    assert sorted(n for n, r in repos.items() if (r or {}).get(queue_daemon.AUTO_PUSH_KEY) is True) == [
        "clinical-mp", "orchestrator"]
