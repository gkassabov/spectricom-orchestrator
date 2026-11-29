# filename: tests/test_close_verify_1.py
"""[CLOSE-VERIFY-1] scripts/close_verify.py — the rule #15 close-out check (S7-CORE-64 first work 5).
Tmp files, a tmp fake orchestrator.py and a tmp git repo only; never the live queue, logs or checkouts."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("close_verify", ROOT / "scripts" / "close_verify.py")
cv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cv)

HEAD = "verify {stem} — repo clinical-mp (brief header: /x/queue/done/{stem}.md) · /tmp/repo"
CLEAN = HEAD + "\n== orch log /x/orch.log\n23:07:07 [INFO   ] 🏁 FINAL STATUS: passed | gate: PASS\n" \
               "== handback briefs/{stem}.handback.md @ 98c1929\n## STATUS: DONE\n"

STATES = {
    "1085": "**MERGED** `774da65a` 2026-11-28 (handback `briefs/0000001085-prescribe-widget-3c-7.handback.md` `## STATUS: DONE`)",
    "1056": "**MERGED (slice 3b-1)** `4e5a34ef` 2026-11-28 (handback `briefs/0000001056-prescribe-widget-3b-1.handback.md`)",
    "1018": "**MERGED** orchestrator `b8c6ab0` 2026-11-28 (handback `briefs/000001018-heavy-lock-priority-hold-1.handback.md`)",
    "1089": "**NOT MERGED** — STOP (d) 22:35 → re-cut 1089r (handback `briefs/0000001089-form-correction-task-1.handback.md`)",
    "1090": "**READY** 2026-11-28 (S7-CORE-66 Lane LM2)",
    "1054": "**MERGED** `cef965fa` 2026-11-28 (no handback named)",
}


def _fake(outputs, calls=None, rc=None):
    def verify(orch, stem):
        if calls is not None:
            calls.append(stem)
        out = outputs.get(stem, CLEAN).format(stem=stem)
        return (rc or {}).get(stem, 0), out
    return verify


def test_c1_merged_rows_reads_the_close_out_shapes():
    rows = cv.merged_rows({"rows": {k: {"state": v} for k, v in STATES.items()}})
    assert rows == [("1085", "0000001085-prescribe-widget-3c-7", "774da65a"),
                    ("1056", "0000001056-prescribe-widget-3b-1", "4e5a34ef"),
                    ("1018", "000001018-heavy-lock-priority-hold-1", "b8c6ab0"),
                    ("1054", None, "cef965fa")]


def test_c2_clean_verify_and_ancestor_pass():
    out = CLEAN.format(stem="s-1")
    assert cv.judge("s-1", "774da65a", 0, out, True) == []
    assert cv.repo_from_verify(out) == ("clinical-mp", "/tmp/repo")


def test_c3_format_miss_refuses():
    out = CLEAN.format(stem="s-1") + "FORMAT MISS (rule #15 (k), L-557): briefs/s-1.handback.md @ 98c1929 has no `## STATUS` line\n"
    p = cv.judge("s-1", "774da65a", 1, out, True)
    assert len(p) == 1 and p[0].startswith("FORMAT MISS")


def test_c4_stopped_and_unfinished_refuse():
    stopped = CLEAN.format(stem="s-1") + "FINAL STATUS is stopped — the handback's status line says STOP / PARTIAL\n"
    assert any("stopped" in x for x in cv.judge("s-1", "abc1234", 1, stopped, True))
    unfinished = HEAD.format(stem="s-1") + "\nno FINAL STATUS line in orch.log — the route has not finished, or was killed\n"
    assert any("no FINAL STATUS" in x for x in cv.judge("s-1", "abc1234", 1, unfinished, True))


def test_c5_cannot_verify_and_bare_nonzero_refuse():
    p = cv.judge("s-1", "abc1234", 2, "verify: s-1 — no orch log: …\n", None)
    assert len(p) == 1 and "exit 2" in p[0] and "no orch log" in p[0]
    p = cv.judge("s-1", "abc1234", 1, CLEAN.format(stem="s-1"), True)
    assert len(p) == 1 and "exit 1" in p[0]


def test_c6_not_ancestor_or_unknown_repo_refuses():
    assert any("not an ancestor of the merge target main" in x
               for x in cv.judge("s-1", "abc1234", 0, CLEAN.format(stem="s-1"), False))
    assert any("could not be read" in x for x in cv.judge("s-1", "abc1234", 0, "odd output\n", None))


def test_c7_missing_stem_or_sha_refuses_without_running_verify():
    calls = []
    assert cv.check_row("1054", None, "cef965fa", Path("/x"), _fake({}, calls)) != []
    assert cv.check_row("1054", "s-1", None, Path("/x"), _fake({}, calls)) != []
    assert calls == []


def _write(tmp_path, rows):
    f = tmp_path / "upd.json"
    f.write_text(json.dumps({"block": "b", "rows": {k: {"state": v} for k, v in rows.items()}}), encoding="utf-8")
    return str(f)


def test_c8_main_exit_codes(tmp_path, capsys):
    ok = {k: STATES[k] for k in ("1085", "1056", "1018", "1089", "1090")}
    calls = []
    rc = cv.main([_write(tmp_path, ok)], verify=_fake({}, calls), ancestor_fn=lambda d, s, t: True,
                 target_fn=lambda r: "main")
    out = capsys.readouterr().out
    assert rc == 0 and calls == ["0000001085-prescribe-widget-3c-7", "0000001056-prescribe-widget-3b-1",
                                 "000001018-heavy-lock-priority-hold-1"]
    assert "3 MERGED row(s), 0 refused" in out
    bad = dict(ok)
    bad["1054"] = STATES["1054"]
    miss = {"0000001056-prescribe-widget-3b-1": CLEAN + "FORMAT MISS (rule #15 (k), L-557): x\n"}
    rc = cv.main([_write(tmp_path, bad)], verify=_fake(miss, rc={"0000001056-prescribe-widget-3b-1": 1}),
                 ancestor_fn=lambda d, s, t: True, target_fn=lambda r: "main")
    out = capsys.readouterr().out
    assert rc == 1 and "❌ row 1056" in out and "❌ row 1054" in out and "✅ row 1085" in out
    assert "4 MERGED row(s), 2 refused" in out


def test_c9_main_usage_and_nothing_to_verify(tmp_path, capsys):
    assert cv.main([]) == 2
    assert cv.main(["--stem", "s-1"]) == 2
    assert cv.main([_write(tmp_path, {"1090": STATES["1090"]})]) == 2
    (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
    assert cv.main([str(tmp_path / "bad.json")]) == 2
    rc = cv.main(["--stem", "s-1", "--sha", "abc1234"], verify=_fake({}), ancestor_fn=lambda d, s, t: True,
                 target_fn=lambda r: "main")
    assert rc == 0


def test_c10_run_verify_passes_no_commit_and_closes_stdin(tmp_path):
    fake = tmp_path / "orchestrator.py"
    fake.write_text("import sys, json\nprint(json.dumps(sys.argv[1:]))\nprint(repr(sys.stdin.read()))\nsys.exit(1)\n")
    rc, out = cv.run_verify(fake, "0000001085-prescribe-widget-3c-7")
    assert rc == 1
    assert json.loads(out.splitlines()[0]) == ["verify", "0000001085-prescribe-widget-3c-7"]
    assert out.splitlines()[1] == "''"


def test_c11_is_ancestor_on_a_real_git_repo(tmp_path):
    g = ["git", "-C", str(tmp_path)]
    subprocess.run(g + ["init", "-q", "-b", "main"], check=True)
    for n in ("a", "b"):
        (tmp_path / n).write_text(n)
        subprocess.run(g + ["add", n], check=True)
        subprocess.run(g + ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", n], check=True)
    first = subprocess.run(g + ["rev-parse", "HEAD~1"], capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run(g + ["checkout", "-q", "-b", "side", first], check=True)
    (tmp_path / "c").write_text("c")
    subprocess.run(g + ["add", "c"], check=True)
    subprocess.run(g + ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "c"], check=True)
    side = subprocess.run(g + ["rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    assert cv.is_ancestor(str(tmp_path), first[:8], "main") is True
    assert cv.is_ancestor(str(tmp_path), side[:8], "main") is False


def test_c12_merge_target_reads_config_and_defaults(tmp_path):
    c = tmp_path / "repos.yaml"
    c.write_text("repos:\n  clinical-mp:\n    merge_target: trunk\n")
    assert cv.merge_target("clinical-mp", c) == "trunk"
    assert cv.merge_target("other", c) == "main"
    assert cv.merge_target("clinical-mp", tmp_path / "missing.yaml") == "main"
