#!/bin/bash
# One-line queue status. Run: ~/spectricom-orchestrator/qstat.sh
# Or alias: alias qstat='~/spectricom-orchestrator/qstat.sh'
ORCH=~/spectricom-orchestrator
REPO=~/spectricom-clinical-mp

echo "=========================================="
echo "  Spectricom Queue Status — $(date '+%a %H:%M:%S')"
echo "=========================================="

# Daemon — its own state, as it last wrote it to queue-state.json (ORCH-YORSIE-SAFETY-1 Y3). The fire
# lock below is a ROUTE, not the daemon: a paused daemon holds none, and must never read as idle.
python3 - "$ORCH" <<'PY'
import json, os, re, sys
from pathlib import Path
orch = Path(sys.argv[1])

def alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except (ProcessLookupError, TypeError, ValueError, OverflowError):
        return False

try:
    st = json.loads((orch / "queue-state.json").read_text())
except FileNotFoundError:
    st = None
except (OSError, ValueError) as e:
    st = {"daemon_status": f"unreadable ({e})"}
st = st if isinstance(st, dict) or st is None else {"daemon_status": "unreadable (not an object)"}
current = ((st or {}).get("current_batch") or {})
if st is None:
    print("⚪ NO DAEMON STATE | no queue-state.json")
else:
    status, pid = st.get("daemon_status") or "-", st.get("pid")
    fields = (f"daemon_status={status} | paused_reason={st.get('paused_reason') or '-'} | "
              f"paused_at={st.get('paused_at') or '-'}")
    live = pid is not None and alive(pid)
    who = "pid not recorded" if pid is None else f"pid={pid} {'alive' if live else 'dead'}"
    if pid is not None and not live and status != "stopped":
        print(f"❌ DAEMON DEAD | {who} | {fields}")
    elif status == "paused":
        print(f"⏸️  DAEMON PAUSED | {who} | {fields}")
        hint = " --reset-consecutive" if str(st.get("paused_reason")).startswith("max-consecutive:") else ""
        print(f"   resume: python3 queue_daemon.py resume{hint}")
    elif status == "running":
        print(f"✅ DAEMON running | {who} | {fields}")
    else:
        print(f"⚪ DAEMON {status} | {who} | {fields}")
queue = orch / "queue"
waiting = [f for f in sorted(queue.glob("*.md")) if f.is_file() and f.name != current.get("file")] if queue.is_dir() else []
print(f"📥 QUEUED {len(waiting)} brief(s) waiting")
# ORCH-QUEUE-PARK-RED-1: the briefs parked after a FAIL(product), each waiting for George, with its reason
parked = queue / "held" / "parked"
for f in sorted(parked.glob("*.md")) if parked.is_dir() else []:
    try:
        why = (parked / f"{f.stem}.reason").read_text(errors="replace").strip()
    except OSError:
        why = "(no reason file)"
    # ORCH-TIMEOUT-PARKS (prefire.TIMEOUT_REASON): out of time, no red
    if re.match(r"\S+ \S+: (?:SAFETY-tier build )?PARKED after a timeout\b", why):
        print(f"{'⚠ SAFETY' if re.match(r'0{7}(?!0)', f.name) else '🅿'} OUT OF TIME {f.name} | set aside, nothing merged, "
              f"the queue goes on; firing it again is a person's act | {why[:160]}")
        continue
    if re.match(r"0{7}(?!0)", f.name):   # SAFETY-RED-PARK-1 (QS-1): a SAFETY route parked, the queue keeps firing
        print(f"⚠ SAFETY PARKED {f.name} | route-caused red, nothing merged, the queue keeps firing; re-cut is Gemma's "
              f"(RA-5) | {why[:160]}")
        continue
    print(f"🅿 PARKED {f.name} | waiting for George | {why[:160]}")
if current.get("file"):
    print(f"▶️  RUNNING {current['file']} | since {current.get('started_at') or '-'}")

# ORCH-GATE-COST-1 D4: the last full-gate result per repo (state/full-gate-<repo>.json, nightly or on demand),
# each repo config/repos.yaml schedules with no result yet, and a nightly run the daemon has in hand.
shown, running = set(), ((st or {}).get("full_gate_running") or {})
icons = {"PASS": "✅", "NEW FAILURES": "❌", "BLOCKED": "🚧"}
try:
    import yaml
    repos = (yaml.safe_load((orch / "config" / "repos.yaml").read_text()) or {}).get("repos") or {}
except Exception:
    repos = {}
# QSTAT-FULL-GATE-TRUTH-1 (Kanban 808): a nightly repo's last result older than this is said STALE under its line, and an
# unreadable state file is said as such — before, the first read green for ever and the second as "never run".
STALE_AFTER_H = 26
from datetime import datetime
for f in sorted((orch / "state").glob("full-gate-*.json")) if (orch / "state").is_dir() else []:
    repo = f.stem[len("full-gate-"):]
    try:
        d = json.loads(f.read_text())
    except (OSError, ValueError) as e:
        shown.add(repo)
        print(f"🌙 FULL-GATE {repo} | ⚠️ unreadable state file {f.name} ({type(e).__name__})")
        continue
    repo = d.get("repo") or repo
    shown.add(repo)
    out = d.get("outcome") or "?"
    print(f"🌙 FULL-GATE {repo} | {icons.get(out, '⚪')} {out} | {str(d.get('finished_at') or '-')[:16]} | "
          f"sha {str(d.get('sha') or '-')[:7]} | {d.get('trigger') or '-'}")
    nightly = (repos.get(repo) or {}).get("full_gate_nightly") if isinstance(repos.get(repo), dict) else None
    try:
        age_h = (datetime.now() - datetime.fromisoformat(str(d.get("finished_at")))).total_seconds() / 3600
    except (TypeError, ValueError):
        age_h = None
    if nightly and age_h is not None and age_h > STALE_AFTER_H:
        print(f"   ⚠️ STALE — {repo}'s last full gate finished {age_h / 24:.1f} days ago (nightly {nightly}; "
              f"over {STALE_AFTER_H} h)")
for name, r in sorted(repos.items()):
    if isinstance(r, dict) and r.get("full_gate_nightly") and name not in shown:
        print(f"🌙 FULL-GATE {name} | ⚪ never run | nightly {r['full_gate_nightly']}")
if running.get("repo"):
    print(f"🌙 FULL-GATE {running['repo']} | running now | since {str(running.get('started_at') or '-')[:16]}")
PY

# [GATE-OVERLOAD-STATUS-1] OVERLOADED unit-gate runs of the last 24 h and how their serial re-runs ended
# (sit-archive/overload-runs.json, written by the gates; read-only). Nothing is printed when there were none.
python3 - "$ORCH" <<'PY'
import json, sys
from datetime import datetime, timedelta
from pathlib import Path
try:
    runs = json.loads((Path(sys.argv[1]) / "sit-archive" / "overload-runs.json").read_text())
    runs = [r for r in runs if isinstance(r, dict)] if isinstance(runs, list) else []
except (OSError, ValueError):
    runs = []
now, recent = datetime.now(), []
for r in runs:
    try:
        if now - datetime.fromisoformat(str(r.get("at"))) <= timedelta(hours=24):
            recent.append(r)
    except (ValueError, TypeError):
        pass
hot = [r for r in recent if r.get("kind") in ("route", "full-gate")]
rr = [r for r in recent if r.get("kind") == "rerun"]
pending = sum(1 for r in runs if (r.get("request") or {}).get("used") is False)
if hot or rr or pending:
    said = {k: sum(1 for r in rr if r.get("result") == k) for k in ("passed", "failed", "unmeasurable")}
    print(f"🏋 OVERLOADED gate runs | {len(hot)} in 24 h | re-runs {said['passed']} passed, {said['failed']} failed, "
          f"{said['unmeasurable']} unmeasurable | {pending} waiting")
PY

# [PILOT-REFRESH-QSTAT-1] the SYNTHETIC pilot (:3006 / :8116, Project fac84705) — which build it runs, how far behind
# clinical-mp main, its last refresh (scripts/pilot_refresh.py: every other day after a PASS nightly, or on demand) and
# that refresh's T1 journey result, in words. Reads only: the pilot app unit, state/pilot-refresh*.json, the markers.
python3 - "$ORCH" "$REPO" "$HOME" <<'PY'
import json, os, re, subprocess, sys
from datetime import date, datetime, timedelta
from pathlib import Path
orch, repo, home = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])

def rj(p):
    try:
        d = json.loads(Path(p).read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}

def when(iso):
    try:
        t = datetime.fromisoformat(str(iso))
    except (TypeError, ValueError):
        return str(iso or "?")
    h = (datetime.now() - t).total_seconds() / 3600
    ago = f"{h * 60:.0f} min ago" if h < 1 else f"{h:.0f} h ago" if h < 48 else f"{h / 24:.0f} days ago"
    return f"{t:%a %b %-d, %H:%M} ({ago})"

def alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except (ProcessLookupError, TypeError, ValueError, OverflowError):
        return False

cfg = rj(orch / "config" / "pilot-refresh.json")
unit = Path(str(cfg.get("units_dir") or home / ".config" / "systemd" / "user")) / "spectricom-pilot-app.service"
try:
    m = re.search(r"^WorkingDirectory=.*/pilot-([0-9a-f]{40})\s*$", unit.read_text(), re.M)
    sha = m.group(1) if m else None
except OSError:
    sha = None
st = rj(orch / "state" / "pilot-refresh.json")
last = st.get("last") or {}
if not sha and not last:
    sys.exit(0)                                   # no pilot on this machine: say nothing
behind = ""
if sha:
    r = subprocess.run(["git", "-C", str(repo), "rev-list", "--count", f"{sha}..main"], capture_output=True, text=True)
    main = subprocess.run(["git", "-C", str(repo), "rev-parse", "--short=8", "main"], capture_output=True, text=True)
    if r.returncode == 0 and r.stdout.strip().isdigit():
        n = int(r.stdout.strip())
        behind = " — the same as main" if n == 0 else f" — {n} commit(s) behind main {main.stdout.strip()}"
print(f"🧪 PILOT :3006 | runs build {sha[:8] if sha else '? (unit unreadable)'}{behind}")
if last:
    icon = {"PASS": "✅", "UP TO DATE": "✅", "SKIPPED": "⏭", "ROLLED BACK": "↩️", "ROLLBACK FAILED": "⛔",
            "BUILD FAILED": "❌", "SWITCH REFUSED": "❌", "REFUSED": "❌"}.get(last.get("outcome"), "⚪")
    print(f"   last refresh {when(last.get('at'))}, {last.get('trigger') or '?'}: {icon} {last.get('outcome')} — "
          f"{str(last.get('detail') or '')[:160]}")
    t1 = last.get("t1") or {}
    if t1.get("summary"):
        rep = f" — report {t1['report']}" if t1.get("report") else ""
        print(f"   T1 journey: {t1['summary'][:200]}{rep}")
    if last.get("outcome") == "ROLLBACK FAILED":
        print("   ⛔ the rollback's health check failed — the pilot needs a human: python3 scripts/pilot_refresh.py health")
else:
    print("   never refreshed by pilot-refresh (the build was set by hand)")
run = rj(orch / "state" / "pilot-refresh-running.json")
if run.get("pid") and alive(run["pid"]):
    print(f"   ▶ refreshing now: {run.get('trigger', '?')}, phase {run.get('phase', '?')}, since {when(run.get('started_at'))}"
          f" — no route fires until it ends")
markers = [m for m in (cfg.get("freeze_markers") or [str(home / "scp-review" / "FREEZE-PILOT")]) if Path(m).exists()]
if markers:
    print(f"   ⏸ tester FREEZE ({', '.join(markers)}) — no refresh while it stands")
if cfg.get("scheduled", True) is False:
    print("   scheduled refresh OFF (config/pilot-refresh.json) — on demand only: python3 queue_daemon.py pilot-refresh")
else:
    every = int(cfg.get("every_days") or 2)
    try:
        nxt = date.fromisoformat(st["last_scheduled_day"]) + timedelta(days=every)
    except (KeyError, TypeError, ValueError):
        nxt = date.today() + timedelta(days=1)
    nxt = max(nxt, date.today() if datetime.now().hour < 3 else date.today() + timedelta(days=1))
    print(f"   next scheduled: after the 02:30 nightly on {nxt:%a %b %-d}, if it PASSES · on demand: "
          f"python3 queue_daemon.py pilot-refresh")
PY

# Route — the fire lock: state/running.json mirrors the newest per-repo lock of an orchestrator fire
if [[ -f "$ORCH/state/running.json" ]]; then
  pid=$(python3 -c "import json; print(json.load(open('$ORCH/state/running.json'))['pid'])" 2>/dev/null)
  batch=$(python3 -c "import json; print(json.load(open('$ORCH/state/running.json'))['batch_id'])" 2>/dev/null)
  if kill -0 "$pid" 2>/dev/null; then
    elapsed=$(ps -p $pid -o etime= 2>/dev/null | xargs)
    echo "✅ ROUTE alive | PID=$pid | elapsed=$elapsed | batch=$batch"
  else
    echo "❌ ROUTE DEAD | stale PID=$pid in running.json | batch=$batch"
  fi
else
  echo "⚪ NO ROUTE | no state/running.json — no fire in progress"
fi

# Watchdog
wd_pid=$(ps -eo pid,cmd | grep "^[ ]*[0-9]\+ /bin/bash /home/gkassa/spectricom-orchestrator/watchdog.sh" | awk "{print \$1}" | head -1)
if [[ -n "$wd_pid" ]]; then
  wd_elapsed=$(ps -p $wd_pid -o etime= 2>/dev/null | xargs)
  echo "✅ WATCHDOG alive | PID=$wd_pid | elapsed=$wd_elapsed"
else
  echo "❌ WATCHDOG not running"
fi

# Toni activity — in the route's own tree (a Yorsie route's or a meta-fire's worktree, else the lock's
# repo_path), not a fixed repo. ORCH-CONTROL-SCOPE-1 C4: a `worktree_mode: parallel` route records route_worktree.
if [[ -f "$ORCH/state/running.json" ]]; then
  branch=$(python3 -c "import json; print(json.load(open('$ORCH/state/running.json'))['branch'])" 2>/dev/null)
  rpath=$(python3 -c "import json; d=json.load(open('$ORCH/state/running.json')); print(d.get('route_worktree') or d.get('meta_fire_worktree') or d.get('repo_path') or '')" 2>/dev/null)
  mod=$([[ -n "$rpath" ]] && cd "$rpath" && git status -s 2>/dev/null | wc -l || echo "?")
  echo "🔥 TONI branch=$branch | tree=${rpath:-?} | uncommitted files=$mod"
fi

# Last 3 commits on main
echo ""
echo "Recent landed commits (clinical-mp main):"
cd "$REPO" && git log --oneline main -3 2>/dev/null | sed 's/^/  /'

# Watchdog last 5 lines
echo ""
echo "Watchdog last 5 lines:"
tail -5 "$ORCH/logs/watchdog.log" 2>/dev/null | sed 's/^/  /'

echo ""
echo "=========================================="
