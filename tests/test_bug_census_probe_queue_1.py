# filename: tests/test_bug_census_probe_queue_1.py
"""BUG-CENSUS-PROBE-QUEUE-1 — `scripts/bug_census.py --bundle` (D-S7CORE90-03): a buildable row that a queued brief
names is the queued route's; a declared still-open probe reads the repo's merge target (`git show`, read-only). Scratch
registries, queue folders, probe files and a git repo under tmp_path.
  PQ-1  queued_ids: queue/, held/ and held/parked/ briefs own an ID; done/, failed/ and a handback do not
  PQ-2  census(queue_dir=…): the row is listed "in a queued brief", not buildable; without queue_dir as before
  PQ-3  load_probes: missing file = none; an entry without repo / path / text or a bad open_when is an error
  PQ-4  probe open: the symptom text is still in the file → buildable, with the probe's words and the sha
  PQ-5  probe fixed: the text is gone → "fix landed"; open_when absent reads the other way
  PQ-6  probe unreadable (no such file, repo not configured) → buildable, said
  PQ-7  CLI --bundle: probe words in the bundle rows; --cache re-runs when the queue changes
"""
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bug_census as bc  # noqa: E402

REG = ("# SCA Bug Registry\n## v1-3 — rows (2026-12-19)\n"
       "- **NEW SCA-DATE-ONE-1 (P3) → OPEN.** a date shows a day early\n"
       "- **NEW SCA-DATE-TWO-1 (P3) → OPEN.** another date\n"
       "- **NEW SCA-DATE-THREE-1 (P4) → OPEN.** a third date\n")


def _git(d, *a):
    subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin", "HOME": str(d)})


def repo(tmp_path, body):
    r = tmp_path / "repo"
    (r / "src").mkdir(parents=True)
    (r / "src" / "a.ts").write_text(body)
    _git(r, "init", "-q", "-b", "main")
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "c1")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {"clinical-mp": {"project_dir": str(r), "merge_target": "main"}}}))
    return r, cfg


def spec(text, ow="present", path="src/a.ts", rp="clinical-mp"):
    return {"repo": rp, "path": path, "text": text, "open_when": ow}


def test_pq1_queued_ids(tmp_path):
    q = tmp_path / "queue"
    for sub in ("held/parked", "done", "failed"):
        (q / sub).mkdir(parents=True)
    (q / "00x-live.md").write_text("## Bug rows: SCA-DATE-ONE-1\n")
    (q / "held" / "parked" / "00y.md").write_text("fixes SCA-DATE-TWO-1")
    (q / "done" / "00z.md").write_text("SCA-DATE-THREE-1")
    (q / "failed" / "00w.md").write_text("SCA-DATE-THREE-1")
    (q / "00v.handback.md").write_text("SCA-DATE-THREE-1")
    got = bc.queued_ids(q, ["SCA-DATE-ONE-1", "SCA-DATE-TWO-1", "SCA-DATE-THREE-1"])
    assert got == {"SCA-DATE-ONE-1": "queue/00x-live.md", "SCA-DATE-TWO-1": "queue/held/parked/00y.md"}
    assert bc.queued_ids(tmp_path / "nope", ["SCA-DATE-ONE-1"]) == {}


def test_pq2_census_queued(tmp_path):
    q = tmp_path / "queue"
    q.mkdir()
    (q / "00x.md").write_text("SCA-DATE-ONE-1")
    c = bc.census([("sca", "r.md", REG)], queue_dir=q)
    assert [r["id"] for r in c["queued"]] == ["SCA-DATE-ONE-1"] and c["counts"]["queued"] == 1
    assert "SCA-DATE-ONE-1" not in [r["id"] for r in c["buildable"]]
    out = bc.render(c)
    assert "· in a queued brief 1" in out and "in a queued brief — the queued route owns it:" in out
    assert "— in queue/00x.md" in out
    plain = bc.census([("sca", "r.md", REG)])
    assert len(plain["buildable"]) == 3 and plain["counts"]["queued"] == 0
    assert "queued" not in bc.render(plain)


def test_pq3_load_probes(tmp_path):
    assert bc.load_probes(tmp_path / "none.yaml") == ({}, None)
    p = tmp_path / "p.yaml"
    p.write_text(yaml.safe_dump({"probes": {"SCA-A-1": {"repo": "r", "path": "x"}}}))
    got, err = bc.load_probes(p)
    assert got == {} and "repo, path and text are required" in err
    p.write_text(yaml.safe_dump({"probes": {"SCA-A-1": spec("t", ow="sometimes")}}))
    assert "open_when must be present or absent" in bc.load_probes(p)[1]
    p.write_text(yaml.safe_dump({"probes": {"SCA-A-1": {"repo": "r", "path": "x", "text": "t"}}}))
    assert bc.load_probes(p) == ({"SCA-A-1": {"repo": "r", "path": "x", "text": "t", "open_when": "present"}}, None)


def test_pq4_probe_open(tmp_path):
    r, cfg = repo(tmp_path, "const d = new Date(raw).toLocaleDateString();\n")
    sha = subprocess.run(["git", "-C", str(r), "rev-parse", "main"], capture_output=True, text=True).stdout[:8]
    got = bc.run_probes(cfg, {"SCA-DATE-ONE-1": spec("toLocaleDateString()")}, ["SCA-DATE-ONE-1"])
    assert got == {"SCA-DATE-ONE-1": ("open", f'probe: src/a.ts has "toLocaleDateString()" at clinical-mp {sha}')}
    c = bc.census([("sca", "r.md", REG)], cfg, probe_specs={"SCA-DATE-ONE-1": spec("toLocaleDateString()")})
    one = next(x for x in c["buildable"] if x["id"] == "SCA-DATE-ONE-1")
    assert one["probe"].startswith("probe: src/a.ts has")


def test_pq5_probe_fixed(tmp_path):
    _, cfg = repo(tmp_path, "const d = formatMemberPlanDate(raw);\n")
    c = bc.census([("sca", "r.md", REG)], cfg, probe_specs={"SCA-DATE-ONE-1": spec("toLocaleDateString()"),
                                                            "SCA-DATE-TWO-1": spec("formatMemberPlanDate", "absent")})
    assert [x["id"] for x in c["verify"]] == ["SCA-DATE-ONE-1", "SCA-DATE-TWO-1"]
    assert c["verify"][0]["wait"].startswith('probe: src/a.ts lacks "toLocaleDateString()"')
    assert c["verify"][1]["wait"].startswith('probe: src/a.ts has "formatMemberPlanDate"')
    assert [x["id"] for x in c["buildable"]] == ["SCA-DATE-THREE-1"]


def test_pq6_probe_unreadable(tmp_path):
    _, cfg = repo(tmp_path, "x\n")
    got = bc.run_probes(cfg, {"SCA-DATE-ONE-1": spec("x", path="src/none.ts"),
                              "SCA-DATE-TWO-1": spec("x", rp="other")}, ["SCA-DATE-ONE-1", "SCA-DATE-TWO-1"])
    assert got["SCA-DATE-ONE-1"] == ("unreadable", "probe unreadable: src/none.ts not at clinical-mp main")
    assert got["SCA-DATE-TWO-1"] == ("unreadable", "probe unreadable: repo other not configured")
    c = bc.census([("sca", "r.md", REG)], cfg, probe_specs={"SCA-DATE-ONE-1": spec("x", path="src/none.ts")})
    assert len(c["buildable"]) == 3 and c["buildable"][0]["probe"].startswith("probe unreadable")


def test_pq7_cli_probe_and_cache(tmp_path, capsys):
    _, cfg = repo(tmp_path, "new Date(raw).toLocaleDateString()\n")
    k = tmp_path / "kanban"
    k.mkdir()
    (k / "SCA_Bug_Registry_v1-3.md").write_text(REG)
    probes = tmp_path / "probes.yaml"
    probes.write_text(yaml.safe_dump({"probes": {"SCA-DATE-ONE-1": spec("toLocaleDateString()")}}))
    q = tmp_path / "queue"
    q.mkdir()
    args = ["--product", "sca", "--no-board-check", "--kanban-dir", str(k), "--config", str(cfg),
            "--areas-file", str(tmp_path / "none.yaml"), "--probes-file", str(probes), "--queue-dir", str(q),
            "--bundle", "--cache", "--cache-file", str(tmp_path / "cache.json")]
    assert bc.main(args) == 0
    out = capsys.readouterr().out
    assert "next bundle: CLINICAL `00` → clinical-mp · area date · 3 row(s)" in out
    assert 'probe: src/a.ts has "toLocaleDateString()"' in out
    assert bc.main(args) == 0
    assert capsys.readouterr().out.startswith("cached ")
    (q / "00x.md").write_text("SCA-DATE-TWO-1")
    assert bc.main(args) == 0
    out = capsys.readouterr().out
    assert not out.startswith("cached ") and "in a queued brief 1" in out
    assert "short: no area has 3 buildable rows" in out
