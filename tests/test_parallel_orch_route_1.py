"""[PARALLEL-ORCH-ROUTE-1] Kanban 1459 (C-2; George 2026-12-11 09:20 ET "aligned with all E1-6"): rule #14 "one code
route at a time" becomes one route per repo for config/repos.yaml `parallel_routes.repos` (clinical-mp + orchestrator);
the queue daemon fires one `parallel_routes.side_repo` (orchestrator) route beside a firing route of another repo of the
set; admission's memory floor still gates both. Everything under tmp_path: a scratch orchestrator dir (state/, queue/,
config, logs), a tmp meminfo, a `sleep` as the live route's pid — never the daemon's state, queue or a real route."""
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import admission  # noqa: E402
import queue_daemon  # noqa: E402

pytestmark = pytest.mark.admission   # conftest: this file sets up meminfo and markers itself
GIB_KB = 1024 * 1024
SHIPPED = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text())
PAR = {"repos": ["clinical-mp", "orchestrator"], "side_repo": "orchestrator"}


@pytest.fixture
def live_pid():
    p = subprocess.Popen(["sleep", "300"])
    yield p.pid
    p.kill()
    p.wait()


class Orch:
    def __init__(self, tmp_path: Path, monkeypatch, parallel=PAR, gib: float = 32):
        self.tmp = tmp_path
        self.dir = tmp_path / "orch"
        (self.dir / "state").mkdir(parents=True)
        (self.dir / "config").mkdir()
        plain = tmp_path / "not-a-repo"
        plain.mkdir()
        repos = {r: {"project_dir": str(plain), "log_subdir": r} for r in ("clinical-mp", "orchestrator", "yorsie")}
        self.cfg = {"repos": repos, "admission": {"max_concurrent_routes": 1, "min_mem_available_gib": 6}}
        if parallel is not None:
            self.cfg["parallel_routes"] = parallel
        self.config = self.dir / "config" / "repos.yaml"
        self.config.write_text(yaml.safe_dump(self.cfg))
        self.meminfo = tmp_path / "meminfo"
        self.mem(gib)
        monkeypatch.setattr(admission, "MEMINFO", self.meminfo)
        monkeypatch.delenv(admission.PARALLEL_ENV, raising=False)

    def mem(self, gib: float):
        self.meminfo.write_text(f"MemTotal:       {20 * GIB_KB} kB\nMemAvailable:   {int(gib * GIB_KB)} kB\n")

    def lock(self, repo: str, batch: str, pid) -> Path:
        p = self.dir / "state" / f"running-{repo}.json"
        p.write_text(json.dumps({"pid": pid, "batch_id": batch, "repo": repo, "branch": f"orch-{batch}"}))
        return p

    def admit(self, repo: str, **kw):
        return admission.admit(repo, orch_dir=self.dir, config_path=self.config, **kw)


# ═══════════════════════════════ admission: one route per repo inside the set ═══════════════════════════════
def test_pr1_orchestrator_admitted_beside_clinical_mp(tmp_path, monkeypatch, live_pid):
    o = Orch(tmp_path, monkeypatch)
    o.lock("clinical-mp", "000000a1-l-x", live_pid)
    ok, why = o.admit("orchestrator")
    assert ok is True and "parallel_routes.repos" in why and "MemAvailable" in why, why


def test_pr2_one_route_per_repo(tmp_path, monkeypatch, live_pid):
    o = Orch(tmp_path, monkeypatch)
    o.lock("orchestrator", "00000x1-orch-x", live_pid)
    ok, why = o.admit("orchestrator")
    assert ok is False and why.startswith("route limit — one route per repo in parallel_routes.repos"), why
    ok, why = o.admit("clinical-mp")
    assert ok is True, why


def test_pr3_a_route_outside_the_set_holds_every_repo(tmp_path, monkeypatch, live_pid):
    o = Orch(tmp_path, monkeypatch)
    o.lock("yorsie", "129-yorsie-today-1", live_pid)
    for repo in ("orchestrator", "clinical-mp", "yorsie"):
        ok, why = o.admit(repo)
        assert ok is False and "route limit" in why and "yorsie 129-yorsie-today-1" in why, (repo, why)


def test_pr4_a_repo_outside_the_set_keeps_the_old_rule(tmp_path, monkeypatch, live_pid):
    o = Orch(tmp_path, monkeypatch)
    o.lock("clinical-mp", "000000a1-l-x", live_pid)
    ok, why = o.admit("yorsie")
    assert ok is False and why.startswith("route limit — 1 live route(s), admission.max_concurrent_routes 1: "), why


def test_pr5_the_memory_floor_still_gates(tmp_path, monkeypatch, live_pid):
    o = Orch(tmp_path, monkeypatch, gib=3)
    o.lock("clinical-mp", "000000a1-l-x", live_pid)
    ok, why = o.admit("orchestrator")
    assert ok is False and why.startswith("memory floor — MemAvailable 3.0 GiB"), why


@pytest.mark.parametrize("how", ["env-off", "no-block", "one-repo"])
def test_pr6_off_is_the_old_rule(tmp_path, monkeypatch, live_pid, how):
    o = Orch(tmp_path, monkeypatch, parallel={"repos": ["orchestrator"]} if how == "one-repo"
             else (None if how == "no-block" else PAR))
    if how == "env-off":
        monkeypatch.setenv(admission.PARALLEL_ENV, "off")
    o.lock("clinical-mp", "000000a1-l-x", live_pid)
    ok, why = o.admit("orchestrator")
    assert ok is False and "admission.max_concurrent_routes 1" in why, why
    assert admission.parallel_repos(o.config) == frozenset() and admission.side_lane_repo(o.config) is None


def test_pr7_a_tagged_claim_beside_the_plain_one(tmp_path, monkeypatch):
    o = Orch(tmp_path, monkeypatch)
    assert o.admit("clinical-mp", claim=True)[0] is True
    ok, why = o.admit("orchestrator", claim=True, claim_tag="side")
    assert ok is True, why
    plain, side = admission.claim_path(o.dir), admission.claim_path(o.dir, tag="side")
    assert plain.is_file() and side.is_file() and side.name.endswith("-side.json")
    assert json.loads(side.read_text())["repo"] == "orchestrator"
    ok, why = o.admit("orchestrator")             # the side claim holds the orchestrator slot
    assert ok is False and "one route per repo" in why, why


def test_pr8_shipped_config():
    assert SHIPPED["parallel_routes"] == {"repos": ["clinical-mp", "orchestrator"], "side_repo": "orchestrator"}
    assert SHIPPED["admission"] == {"max_concurrent_routes": 1, "min_mem_available_gib": 6}


# ═══════════════════════════════ the daemon's side lane ═══════════════════════════════
class Daemon:
    def __init__(self, o: Orch, monkeypatch):
        self.o = o
        self.queue = o.dir / "queue"
        self.queue.mkdir()
        for name, val in (("ORCH_DIR", o.dir), ("QUEUE_DIR", self.queue), ("QUEUE_DONE", self.queue / "done"),
                          ("QUEUE_FAILED", self.queue / "failed"), ("QUEUE_STATE", o.tmp / "queue-state.json"),
                          ("REPOS_CONFIG", o.config), ("LOG_DIR", o.tmp / "logs")):
            monkeypatch.setattr(queue_daemon, name, val)
        monkeypatch.setattr(queue_daemon, "auto_close", lambda *a, **k: "closed (test)")
        monkeypatch.setattr(queue_daemon, "auto_push", lambda *a, **k: "not pushed (test)")
        self.d = queue_daemon.QueueDaemon()
        self.d.config.update(cooldown_seconds=0, model="m", effort="e")
        self.d.is_daemon = True
        self.d.status = "running"
        self.d.main_repo = "clinical-mp"
        self.d.current_batch = {"file": "000000a1-l-x.md", "started_at": datetime.now().isoformat()}
        self.d._self_merge_step = lambda name, repo: True
        self.runs = []

        def _route(cmd, name, log_path, **kw):
            self.runs.append((name, cmd, kw))
            Path(log_path).parent.mkdir(parents=True, exist_ok=True)
            Path(log_path).write_text("route output\nFINAL STATUS: passed\n")
            return 0
        self.d._run_route = _route

    def brief(self, stem: str, repo: str) -> Path:
        p = self.queue / f"{stem}.md"
        p.write_text(f"#!queue repo={repo}\n\n# {stem}\n")
        return p

    def fire(self):
        name = self.d._side_lane_fire()
        if self.d.side_thread is not None:
            self.d.side_thread.join(30)
        return name


@pytest.fixture
def daemon(tmp_path, monkeypatch, live_pid):
    o = Orch(tmp_path, monkeypatch)
    o.lock("clinical-mp", "000000a1-l-x", live_pid)
    dm = Daemon(o, monkeypatch)
    dm.brief("000000a1-l-x", "clinical-mp")
    return dm


def test_sl1_fires_one_orchestrator_route_beside_clinical_mp(daemon):
    daemon.brief("000000b2-l-y", "clinical-mp")
    daemon.brief("00000o1-orch-a", "orchestrator")
    daemon.brief("00000o2-orch-b", "orchestrator")
    assert daemon.fire() == "00000o1-orch-a.md"
    assert [r[0] for r in daemon.runs] == ["00000o1-orch-a.md"]
    name, cmd, kw = daemon.runs[0]
    assert kw.get("side") is True and kw.get("wall", {}).get("seconds")
    assert "--repo orchestrator" in cmd and "-side.json" in cmd and "EXECUTOR_AUTH_CHECKED" not in cmd
    d = daemon.d
    assert d.side_batch is None and d.side_process is None
    assert d.current_batch["file"] == "000000a1-l-x.md", "the main route's record is untouched"
    assert (daemon.queue / "done" / "00000o1-orch-a.md").is_file()
    assert d.completed[-1]["file"] == "00000o1-orch-a.md" and d.completed[-1]["kanban"] == "closed (test)"
    assert not list((daemon.o.dir / "state").glob("admitted-*-side.json")), "the side claim is released"


@pytest.mark.parametrize("main_repo", [None, "orchestrator", "yorsie"])
def test_sl2_only_beside_another_repo_of_the_set(daemon, main_repo):
    daemon.d.main_repo = main_repo
    daemon.brief("00000o1-orch-a", "orchestrator")
    assert daemon.fire() is None and daemon.runs == []


@pytest.mark.parametrize("hold", ["paused", "red_lane", "recheck", "side_live", "max_consecutive", "not_daemon"])
def test_sl3_holds(daemon, hold):
    d = daemon.d
    if hold == "paused":
        d.status = "paused"
    elif hold == "red_lane":
        d.red_lane = "000000a1-l-x.md"
    elif hold == "recheck":
        d.recheck = "000000a1-l-x.md"
    elif hold == "side_live":
        d.side_batch = {"file": "00000o0-orch-z.md", "repo": "orchestrator"}
    elif hold == "max_consecutive":
        d.consecutive_count = d.config["max_consecutive"]
    else:
        d.is_daemon = False
    daemon.brief("00000o1-orch-a", "orchestrator")
    assert daemon.fire() is None and daemon.runs == []


def test_sl4_admission_refusal_waits_quietly(daemon, capsys):
    daemon.o.mem(3)
    daemon.brief("00000o1-orch-a", "orchestrator")
    assert daemon.fire() is None and daemon.fire() is None and daemon.runs == []
    out = capsys.readouterr().out
    assert out.count("side lane: 00000o1-orch-a.md waits — memory floor") == 1, out


def test_sl5_no_block_no_side_lane(tmp_path, monkeypatch, live_pid):
    o = Orch(tmp_path, monkeypatch, parallel=None)
    o.lock("clinical-mp", "000000a1-l-x", live_pid)
    dm = Daemon(o, monkeypatch)
    dm.brief("00000o1-orch-a", "orchestrator")
    assert dm.fire() is None and dm.runs == []


def test_sl6_the_main_loop_skips_the_side_repo_while_it_is_live(daemon):
    q = [daemon.brief("000000b2-l-y", "clinical-mp"), daemon.brief("00000o1-orch-a", "orchestrator"),
         daemon.brief("00000o2-orch-b", "orchestrator")]
    d = daemon.d
    assert d._side_filter(q) == q
    d.side_batch = {"file": "00000o1-orch-a.md", "repo": "orchestrator"}
    assert d._side_filter(q) == [q[0]]
    d.recheck = "00000o2-orch-b.md"
    assert d._side_filter(q) == [q[0], q[2]]


def test_sl7_run_route_side_slot_and_the_main_poll(tmp_path, monkeypatch):
    d = queue_daemon.QueueDaemon.__new__(queue_daemon.QueueDaemon)
    d.current_batch, d.current_process, d.side_process = {"wall": {"seconds": 60, "describe": "t"}}, None, None
    ticks = []
    d._side_lane_tick = lambda: ticks.append(1)
    monkeypatch.setattr(queue_daemon, "ROUTE_POLL_S", 0.05)
    log = tmp_path / "r.log"
    assert queue_daemon.QueueDaemon._run_route(d, "sleep 0.4", "a.md", log) == 0
    assert ticks and d.current_process is not None and d.side_process is None
    ticks.clear()
    d.current_process = None
    assert queue_daemon.QueueDaemon._run_route(d, "sleep 0.3", "b.md", log, wall={"seconds": 60, "describe": "s"},
                                               side=True) == 0
    assert ticks == [] and d.side_process is not None and d.current_process is None


def test_sl8_a_red_side_route_ends_as_any_route(daemon):
    daemon.d.config["stop_on_failure"] = False
    daemon.brief("00000o1-orch-a", "orchestrator")

    def _red(cmd, name, log_path, **kw):
        Path(log_path).parent.mkdir(parents=True, exist_ok=True)
        Path(log_path).write_text("route output\n")
        return 1
    daemon.d._run_route = _red
    assert daemon.fire() == "00000o1-orch-a.md"
    d = daemon.d
    assert d.failed[-1]["file"] == "00000o1-orch-a.md" and d.side_batch is None
    assert (daemon.queue / "failed" / "00000o1-orch-a.md").is_file()
    assert d.current_batch["file"] == "000000a1-l-x.md"


def test_sl9_state_names_the_side_route(daemon):
    assert "side_batch" in queue_daemon.DAEMON_OWNED_KEYS
    daemon.d.side_batch = {"file": "00000o1-orch-a.md", "repo": "orchestrator"}
    daemon.d._save_state()
    state = json.loads((daemon.o.tmp / "queue-state.json").read_text())
    assert state["side_batch"]["file"] == "00000o1-orch-a.md"
