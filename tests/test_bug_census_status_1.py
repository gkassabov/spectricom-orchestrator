# filename: tests/test_bug_census_status_1.py
"""BUG-CENSUS-STATUS-1 + BUG-CENSUS-WAITING-1 — `scripts/bug_census.py` reads each ID's newest state in the forms the
registry writes, and lists apart the open IDs that something else already carries (S7-CORE-84 Lane B: VJ1's lane found
most of BC1's first live top 5 closed, deferred or waiting on a ruling). Scratch registry and Kanban under tmp_path.
  BS-1  bold list labels anywhere on the line (`**FIXED (2):**`, `**Checked and left OPEN (…):**`, `**CLOSED (…)**`,
        `**Lane R2 checked …, no defect → CLOSED (…):**`) give the IDs after them their state
  BS-2  `<ID> CLOSED NOT A DEFECT` is closed; `Fixed by `<sha>`` in the ID's own head is closed; "NOT fixed by" is not
  BS-3  an arrow to a Kanban row anywhere in the ID's own text is routed (`OPEN **P1** (…) → Kanban 402`, `→ their
        routes Kanban 962 / 963 are MERGED`); `→ P4, DEFERRED` is held; a later `**Held:**` label holds an older OPEN;
        `A · B → all two plus the existing candidates C and D → FIXED` closes all four
  BS-4  an ID inside another ID's still-open parenthesis is a reference: it takes no state there
  BS-5  waiting: "waits for", "George's" (a bare separator reads the next ID's words, an ID with its own words keeps
        them), "pending Dr K", "→ Roadmap", "→ after T3"
  BS-6  fix landed: "fixed in …", "re-sweep"
  BS-7  a bare sweep line's OPEN takes its words from the newest older open line; an older close stops the search
  BS-8  WITHDRAWN is closed, REOPENED open
  BS-9  the Kanban: an open ID a numbered row's Item names is listed apart with the row; --no-board-check keeps it
        buildable; no Kanban file is no check; the Kanban file joins the cache key; the render names every group
"""
import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bug_census as bc  # noqa: E402

REG = """# SCA Bug Registry
## v1-20 — sweeps and close-outs
- Sweep at main. **FIXED (2):** SCA-IL-A-1, SCA-IL-B-1. **Checked and left OPEN (evidence partial):** SCA-IL-C-1 (a reason of its own).
- **Lane R2 checked at main `abc1234`, no defect → CLOSED (not a defect):** SCA-LR-1 · SCA-LR-2 (covered by the U-1 rule).
- **CLOSED (orchestrator `707b2e0`)** SCA-CL-1 at `0640837` (658).
## v1-19 — SCA-NAD-1 CLOSED NOT A DEFECT (measured; lock test in 751); SCA-OTHER-1 → route 751.
- **SCA-FB-1** (P2): the executor login is now checked. Fixed by `ce776e0` (2026-11-11). · **SCA-NFB-1 (P2) stays OPEN — NOT fixed by `cba55a71`** (the service was warm).
- 10-24 review: SCA-KA-1 OPEN **P1 SAFETY** (marks lost on reload) → Kanban 402 MARKS-1 (queue 341a).
- SCA-KB-1, SCA-KB-2 → their routes Kanban 962 / 963 are MERGED on main.
- **SCA-DEF-1 → P4, DEFERRED, not routed** (George 09:51).
- **NEW SCA-ALL-A-1 (P4; reopens the 0000hb6 fix — its per-test 30 s / 60 s budgets overrode the file level)** · **NEW SCA-ALL-B-1 (P4)** → all two plus the existing candidates SCA-ALL-C-1 and SCA-ALL-D-1 → **FIXED** at `88723f1` (route hb7).
- **Held:** SCA-H-1 (until RM-I-9).
- Sweep: SCA-NEST-1 (Kanban 1122 names only SCA-NEST-REF-1; stays OPEN, wording with Dr K).
- **Still OPEN, single rows:** SCA-W-1 (P2 privacy) waits for the member write-scope work.
- **Not closed (carried):** SCA-W-2 and SCA-W-3 (3) — George's · SCA-W-4 (P3, pending Dr K) · SCA-W-5 (P4, one sighting).
- **NEW SCA-W-6 (P2 proposed; OPEN → Roadmap §4BW.9, ruled).** Body.
- **Still open, unchanged:** SCA-V-1 (link) — fixed in the orchestrator by isolated deps but not re-verified.
- **Not closed:** SCA-V-2 (P1 SAFETY; no rule #21 re-sweep this session).
- **Checked and still OPEN at `main`:** SCA-OL-1 (a merge names the number) · SCA-OL-3 (no merge).
- **SCA-WD-1 → WITHDRAWN as a new row; SCA-WD-OLD-1 REOPENED (search part):** found again.

| ID | Severity | Status | Note |
|---|---|---|---|
| SCA-OL-2 | P2 | OPEN | unchanged |
| SCA-W-7 | P3 | OPEN → after T3 | carried for routing |

## v1-12 — older
- **SCA-OL-1 / -2** → still **MITIGATED** through the BFF; close at 1b-ii (blocked on production hosting, on hold).
- **SCA-OL-3 → FIXED** at `dddd444`.
- **SCA-NEST-REF-1 → FIXED** at `abcdef1`.

| ID | Severity | Status | Note |
|---|---|---|---|
| SCA-OL-2 | P2 | **OPEN — needs Dr. K** | unchanged |

## v1-5 — the first sightings
- **NEW SCA-IL-A-1 (P1) → OPEN.** · **NEW SCA-IL-B-1 (P2) → OPEN.** · **NEW SCA-IL-C-1 (P2) → OPEN.**
- **NEW SCA-LR-1 (P3) → OPEN.** · **NEW SCA-LR-2 (P3) → OPEN.** · **NEW SCA-CL-1 (P2) → OPEN.**
- **NEW SCA-NAD-1 (P2) → OPEN.** · **NEW SCA-FB-1 (P2) → OPEN.** · **NEW SCA-NFB-1 (P2) → OPEN.**
- **NEW SCA-H-1 (P2) → OPEN.** · **NEW SCA-OL-3 (P2) → OPEN.** Its fix is pending Dr K.
- **NEW SCA-NEST-REF-1 (P3) → OPEN.**
"""
YOR = "## Version: v1.3\n- **BUG-S7CORE22-Y09 (P2) → OPEN.** a yorsie row\n"
KAN_HEAD = "| # | Item | Owner-value | Brief | State | Executor | Scope |\n|---|---|---|---|---|---|---|\n"
KAN = (KAN_HEAD
       + "| 1721 | `VJ-1` (SCA-W-5, P4; repo clinical-mp) | x | `b.md` | READY (dry run green) | `e` | s |\n"
       + "| 402 | `MARKS-1` (SCA-IL-C-1; P2) | x | `c.md` | merged `abcdef12` (auto-close) | `e` | s |\n")


def _states():
    return {i: r for i, r in bc.parse(REG).items()}


@pytest.fixture
def world(tmp_path):
    k = tmp_path / "canon"
    k.mkdir()
    (k / "SCA_Bug_Registry_v1-20.md").write_text(REG, encoding="utf-8")
    (k / "Yorsie_Bug_Registry_v1-3.md").write_text(YOR, encoding="utf-8")
    (k / "SCP_Kanban_v0-9.md").write_text("# board\n" + KAN, encoding="utf-8")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"kanban_dir": str(k), "repos": {}}))
    return {"k": k, "cfg": cfg, "cache": tmp_path / "state" / "c.json"}


def _run(w, capsys, *extra):
    rc = bc.main(["--kanban-dir", str(w["k"]), "--config", str(w["cfg"]), "--no-git-check", *extra])
    return rc, capsys.readouterr()


def test_bs1_bold_labels_anywhere_on_the_line():
    s = _states()
    assert s["SCA-IL-A-1"]["cls"] == "closed" and s["SCA-IL-B-1"]["cls"] == "closed"
    assert s["SCA-IL-C-1"]["cls"] == "open" and s["SCA-IL-C-1"]["wait_kind"] is None
    assert s["SCA-LR-1"]["cls"] == "closed" and s["SCA-LR-2"]["cls"] == "closed"
    assert s["SCA-CL-1"]["cls"] == "closed"


def test_bs2_not_a_defect_and_fixed_by():
    s = _states()
    assert s["SCA-NAD-1"]["cls"] == "closed"
    assert s["SCA-FB-1"]["state"] == "FIXED" and s["SCA-FB-1"]["cls"] == "closed"
    assert s["SCA-NFB-1"]["cls"] == "open"


def test_bs3_kanban_arrows_deferred_and_held():
    s = _states()
    assert s["SCA-KA-1"]["cls"] == "routed"
    assert s["SCA-KB-1"]["cls"] == "routed" and s["SCA-KB-2"]["cls"] == "routed"
    assert s["SCA-DEF-1"]["cls"] == "held"
    assert s["SCA-H-1"]["cls"] == "held"
    for i in ("SCA-ALL-A-1", "SCA-ALL-B-1", "SCA-ALL-C-1", "SCA-ALL-D-1"):   # "→ all two plus the existing … → FIXED"
        assert s[i]["cls"] == "closed", i


def test_bs4_an_id_inside_another_ids_parenthesis_is_a_reference():
    s = _states()
    assert s["SCA-NEST-REF-1"]["cls"] == "closed"            # from its own line, not "stays OPEN" around it
    assert (s["SCA-NEST-1"]["cls"], s["SCA-NEST-1"]["wait_kind"]) == ("open", "waiting")
    assert "Dr K" in s["SCA-NEST-1"]["wait"]


def test_bs5_waiting_words():
    s = _states()
    for i in ("SCA-W-1", "SCA-W-2", "SCA-W-3", "SCA-W-4", "SCA-W-6", "SCA-W-7"):
        assert (s[i]["cls"], s[i]["wait_kind"]) == ("open", "waiting"), i
    assert s["SCA-W-2"]["wait"] == "George's"                 # a bare separator reads the next ID's words
    assert s["SCA-W-4"]["wait"].lower() == "pending"          # its own words, not the next ID's
    assert s["SCA-W-5"]["wait_kind"] is None                  # "(P4, one sighting)" — nothing to wait on


def test_bs6_fix_landed():
    s = _states()
    assert (s["SCA-V-1"]["cls"], s["SCA-V-1"]["wait_kind"]) == ("open", "verify")
    assert (s["SCA-V-2"]["cls"], s["SCA-V-2"]["wait_kind"]) == ("open", "verify")


def test_bs7_older_open_lines_give_a_bare_sweep_its_words():
    s = _states()
    assert (s["SCA-OL-1"]["wait_kind"], s["SCA-OL-1"]["wait"]) == ("waiting", "blocked on")
    assert s["SCA-OL-2"]["wait_kind"] == "waiting" and "Dr" in s["SCA-OL-2"]["wait"]
    assert s["SCA-OL-3"]["cls"] == "open" and s["SCA-OL-3"]["wait_kind"] is None   # the older FIXED stops the search


def test_bs8_withdrawn_and_reopened():
    s = _states()
    assert s["SCA-WD-1"]["cls"] == "closed"
    assert s["SCA-WD-OLD-1"]["cls"] == "open"


def test_bs9_the_kanban_and_the_groups(world, capsys):
    rc, out = _run(world, capsys, "--json")
    assert rc == 0
    d = json.loads(out.out)
    assert d["board_file"] == "SCP_Kanban_v0-9.md"
    board = {r["id"]: r["board"] for r in d["board"]}
    assert board["SCA-W-5"] == ["1721 READY"]
    assert "SCA-IL-C-1" in board
    build = [r["id"] for r in d["buildable"]]
    for i in ("SCA-W-5", "SCA-IL-C-1", "SCA-W-1", "SCA-V-1", "SCA-OL-1", "SCA-NEST-1"):
        assert i not in build, i
    assert {"SCA-NFB-1", "SCA-OL-3", "SCA-WD-OLD-1", "BUG-S7CORE22-Y09"} <= set(build)
    assert {r["id"] for r in d["verify"]} == {"SCA-V-1", "SCA-V-2"}
    assert "SCA-W-4" in {r["id"] for r in d["waiting"]}
    k = d["counts"]
    assert k["buildable"] == len(d["buildable"]) and k["board"] == len(d["board"])
    assert k["open"] == k["buildable"] + k["named"] + k["board"] + k["verify"] + k["waiting"]
    rc, out = _run(world, capsys, "--json", "--no-board-check")
    d2 = json.loads(out.out)
    assert d2["board_file"] is None and "SCA-W-5" in [r["id"] for r in d2["buildable"]]
    rc, out = _run(world, capsys)
    first = out.out.splitlines()[0]
    assert first.startswith("bug census of SCA_Bug_Registry_v1-20.md + Yorsie_Bug_Registry_v1-3.md (read-only)")
    assert first.endswith("· Kanban rows from SCP_Kanban_v0-9.md")
    for head in ("on the Kanban, registry still open", "fix landed, registry still open",
                 "waiting on a person or a decision"):
        assert head in out.out, head
    assert "Kanban 1721 READY" in out.out and '"blocked on"' in out.out
    (world["k"] / "SCP_Kanban_v0-9.md").unlink()
    rc, out = _run(world, capsys, "--json")
    d3 = json.loads(out.out)
    assert rc == 0 and d3["board_file"] is None and d3["board"] == []


def test_bs9_the_kanban_file_joins_the_cache_key(world, capsys):
    c = ["--cache", "--cache-file", str(world["cache"])]
    rc, first = _run(world, capsys, *c)
    assert "cached" not in first.out.splitlines()[0]
    rc, hit = _run(world, capsys, *c)
    assert hit.out.startswith("cached ") and "SCP_Kanban_v0-9.md" in hit.out.splitlines()[0]
    (world["k"] / "SCP_Kanban_v0-10.md").write_text("# board\n" + KAN_HEAD, encoding="utf-8")
    rc, bump = _run(world, capsys, *c)
    assert not bump.out.startswith("cached") and "SCP_Kanban_v0-10.md" in bump.out.splitlines()[0]
