"""[FLAKE-CENSUS-SINCE-FIX-1] S7-CORE-85 Lane ORCH2 — rule #17 / D-S7CORE83-08: "twice-seen = ≥2 archive sightings
since the file's last fix commit". The census counted the whole archive (live 2026-12-15: 130 TWICE-SEEN files; 8 since
their last change); `--since-fix` counts each file only from the commit that last changed it on its repo's merge
target (config/repos.yaml project_dir), read with `git log -1` only.
  SF-1  a real tmp repo, the file changed on 12-10: sightings on 12-01 / 12-05 drop, 12-11 / 12-12 stay → 2 runs,
        TWICE-SEEN, the `since:` line names the commit; without the flag, today's 4 runs
  SF-2  one sighting after the change → not TWICE-SEEN; none after → "seen 0 times in the archive since its last
        change" for a --file query
  SF-3  a repo with no project_dir, or a file git never saw → every sighting kept, said in the notes and on its row
  SF-4  --json carries since_fix {repo:file: [sha, at] or null}; --repo / --file narrow what is looked up
  SF-5  git_last_change: the commit time as local naive ISO (comparable with the archive's stamps); None off a repo
  SF-6  read-only: the repo's HEAD, refs and status are unchanged
All on tmp_path; the live archive and repos are never read.
"""
import io
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

import flake_census as fc  # noqa: E402
from tests.test_flake_census_1 import B, C, unit, world  # noqa: E402


def git(repo, *args, date=None):
    env = {**os.environ, "GIT_AUTHOR_DATE": date or "2026-12-01T00:00:00", "GIT_COMMITTER_DATE": date or
           "2026-12-01T00:00:00"}
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True,
                          env=env).stdout.strip()


def project(tmp_path, changed_at="2026-12-10T12:00:00"):
    repo = tmp_path / "project"
    (repo / "src").mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@t")
    git(repo, "config", "user.name", "t")
    (repo / B).write_text("one\n")
    (repo / C).write_text("one\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "first", date="2026-11-01T12:00:00")
    (repo / B).write_text("fixed\n")
    git(repo, "commit", "-qam", "fix b", date=changed_at)
    return repo


def yaml_for(repo):
    return (f"repos:\n  clinical-mp:\n    log_subdir: clinical-mp\n    project_dir: {repo}\n    merge_target: main\n"
            f"  orchestrator: {{}}\n")


def run(w, argv):
    out = io.StringIO()
    rc = fc.main(argv, archive=w[0], logs_dir=w[1], repos_yaml=w[2], out=out)
    return rc, out.getvalue()


SIGHTS = [unit("2026-12-01T10:00:00", "r1", [B]), unit("2026-12-05T10:00:00", "r2", [B]),
          unit("2026-12-11T10:00:00", "r3", [B]), unit("2026-12-12T10:00:00", "r4", [B])]


def test_sf1_counts_from_the_last_change(tmp_path):
    repo = project(tmp_path)
    w = world(tmp_path, units=SIGHTS, yaml_text=yaml_for(repo))
    rc, out = run(w, [])
    row = [x for x in out.splitlines() if B in x][0]
    assert row.split()[0] == "4" and row.endswith("TWICE-SEEN")                 # today's whole-archive count
    rc, out = run(w, ["--since-fix"])
    lines = out.splitlines()
    i = next(k for k, x in enumerate(lines) if B in x)
    assert rc == 0 and lines[i].split()[0] == "2" and lines[i].endswith("TWICE-SEEN")
    sha = git(repo, "rev-parse", "main")
    assert lines[i + 1].strip() == f"since: its last change {sha[:7]} 2026-12-10T12:00"
    assert "since-fix: 1 file(s) counted from their last change" in out


def test_sf2_after_the_change_only(tmp_path):
    repo = project(tmp_path)
    w = world(tmp_path, units=SIGHTS[:3], yaml_text=yaml_for(repo))
    rc, out = run(w, ["--since-fix"])
    row = [x for x in out.splitlines() if B in x][0]
    assert row.split()[0] == "1" and not row.endswith("TWICE-SEEN")
    (tmp_path / "two").mkdir()
    w2 = world(tmp_path / "two", units=SIGHTS[:2], yaml_text=yaml_for(repo))
    rc, out = run(w2, ["--since-fix", "--file", B])
    assert f"{B}: seen 0 times in the archive since its last change" in out


def test_sf3_unreadable_change_keeps_everything(tmp_path):
    w = world(tmp_path, units=SIGHTS)                    # world's yaml: no project_dir
    rc, out = run(w, ["--since-fix"])
    lines = out.splitlines()
    i = next(k for k, x in enumerate(lines) if B in x)
    assert lines[i].split()[0] == "4" and lines[i + 1].strip().startswith("since: last change unreadable")
    assert "1 with no readable last change — counted over the whole archive" in out
    repo = project(tmp_path / "p2")
    (tmp_path / "w2").mkdir()
    w2 = world(tmp_path / "w2", units=[unit("2026-12-11T10:00:00", "r1", ["src/never.test.ts"]),
                                       unit("2026-12-12T10:00:00", "r2", ["src/never.test.ts"])],
               yaml_text=yaml_for(repo))
    rc, out = run(w2, ["--since-fix"])
    row = [x for x in out.splitlines() if "src/never.test.ts" in x][0]
    assert row.split()[0] == "2" and row.endswith("TWICE-SEEN")


def test_sf4_json_and_narrowing(tmp_path, monkeypatch):
    repo = project(tmp_path)
    w = world(tmp_path, units=SIGHTS + [unit("2026-12-11T10:00:00", "r3", [C])], yaml_text=yaml_for(repo))
    seen = []
    real = fc.git_last_change
    monkeypatch.setattr(fc, "git_last_change", lambda d, ref, f: seen.append(f) or real(d, ref, f))
    rc, out = run(w, ["--since-fix", "--file", B, "--json"])
    d = json.loads(out)
    assert seen == [B] and list(d["since_fix"]) == [f"clinical-mp:{B}"]
    assert d["since_fix"][f"clinical-mp:{B}"][0] == git(repo, "rev-parse", "main")
    assert d["report"]["clinical-mp"][B]["runs"] == 2


def test_sf5_git_last_change(tmp_path):
    repo = project(tmp_path)
    sha, at = fc.git_last_change(str(repo), "main", B)
    assert sha == git(repo, "rev-parse", "main") and at.startswith("2026-12-10T12:00:00") and "+" not in at
    assert fc.git_last_change(str(repo), "main", "src/none.ts") is None
    assert fc.git_last_change(str(tmp_path / "nope"), "main", B) is None


def test_sf6_read_only(tmp_path):
    repo = project(tmp_path)
    before = (git(repo, "rev-parse", "HEAD"), git(repo, "for-each-ref"), git(repo, "status", "--porcelain"))
    w = world(tmp_path, units=SIGHTS, yaml_text=yaml_for(repo))
    run(w, ["--since-fix"])
    assert (git(repo, "rev-parse", "HEAD"), git(repo, "for-each-ref"), git(repo, "status", "--porcelain")) == before
