"""[PREFIRE-SIT-STRING-GREP-1] L-803 (K6 "No allergies recorded" → nightly SIT red, finalize-summary-sync-1); S7-CORE-82
OPX-5 gate missing "SIT string grep"; RA-3 (George 2026-11-28 10:13 ET "yes on ra 1-8": a change that only adds a check).

At enqueue prefire reads the rendered words a brief's patch adds or removes in non-test JS/TS source (a quoted phrase
with a space starting with a capital; JSX text between tags) and greps the files under `sit_string_roots` for the
phrase and for each word of five or more letters quoted on its own with a capital first ('Word' — a lower-case quoted
word in a SIT is mostly a FHIR code); a file holding one is named under '## RULE #8'.
  SS-1  an added phrase whose word a SIT quotes ('Allergies') ⇒ "SITSTR ❌ PREFIRE-SIT-STRING-GREP" naming that SIT;
        a SIT quoting the word in lower case (a code) is not asked for
  SS-2  a removed phrase a SIT holds whole, and its word, named under RULE #8 ⇒ no problem, a "✅" summary
  SS-3  JSX text between tags is read (a removed heading)
  SS-4  class names, one-word / lower-case quotes, imports and comments are not rendered words
  SS-5  a term in more than sit_string_max_hits files is too common, said
  SS-6  not judged: PREFIRE_SIT_STRINGS=off / PREFIRE_DRY_FLOOR=off, no key, no patch named (said)
  SS-7  check() runs the floor only with enqueue=True
  SS-8  the shipped config: clinical-mp reads sit; orchestrator has no key
A temp git repo stands in for the brief's repo (its `main`); config/repos.yaml and HOME are tmp_path.
"""
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402

FILES = {
    "src/lib/avs/format.ts": "export const COPY = {\n  none: 'No known allergies',\n};\n",
    "src/pages/Page.tsx": "export function P() {\n  return <h2>Medications</h2>;\n}\n",
    "sit/integration/summary.integration.test.tsx":
        "const HEADINGS = ['Allergies', 'Plan'];\nit('x', () => expect(times('Allergies')).toBe(1));\n",
    "sit/integration/other.integration.test.ts": "it('y', () => expect(text).toContain('No known allergies'));\n",
    "sit/integration/meds.integration.test.tsx": "it('m', () => expect(screen.getByText(\"Medications\")).toBeTruthy());\n",
    "sit/integration/codes.integration.test.ts": "it('c', () => expect(obs.status).toBe('allergies'));\n",
    "sit/integration/n1.integration.test.ts": "it('n', () => expect(h).toBe('Notes'));\n",
    "sit/integration/n2.integration.test.ts": "it('n', () => expect(h).toBe('Notes'));\n",
    "sit/integration/plain.integration.test.ts": "it('z', () => expect(1).toBe(1));\n",
}


def patch(path: str, minus: str, plus: str) -> str:
    return ("diff --git a/%s b/%s\n--- a/%s\n+++ b/%s\n@@ -1,1 +1,1 @@\n-%s\n+%s\n"
            % (path, path, path, path, minus, plus))


ADD_PHRASE = patch("src/lib/avs/format.ts", "  none: 'No known allergies',", "  none: 'No allergies recorded',")
JSX = patch("src/pages/Page.tsx", "  return <h2>Medications</h2>;", "  return <h2>Medicine list</h2>;")
BOTH_NAMED = ("- `sit/integration/summary.integration.test.tsx` — not affected: counts the heading, the new words "
              "keep one heading.\n- `sit/integration/other.integration.test.ts` — re-pinned to the new words.\n")


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def ss(tmp_path, monkeypatch):
    repo = tmp_path / "cmp"
    for p, t in FILES.items():
        (repo / p).parent.mkdir(parents=True, exist_ok=True)
        (repo / p).write_text(t)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "base")
    cfg = tmp_path / "repos.yaml"

    def config(**extra):
        entry = {"project_dir": str(repo), "merge_target": "main", "sit_string_roots": ["sit"]}
        entry.update(extra)
        cfg.write_text(yaml.safe_dump({"repos": {"clinical-mp": entry,
                                                 "bare": {"project_dir": str(repo), "merge_target": "main"}}}))
        prefire._floor_cache.clear()
    config()
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.setenv("HOME", str(tmp_path))
    for env in ("PREFIRE_DRY_FLOOR", "PREFIRE_SIT_STRINGS", "PREFIRE_SCAN_LITERALS", "PREFIRE_MOUNT_READS"):
        monkeypatch.delenv(env, raising=False)
    (tmp_path / "_eos").mkdir()
    n = [0]

    def brief(text: str, rule8: str = "No grant.", repo_name: str = "clinical-mp", name_patch: bool = True) -> Path:
        n[0] += 1
        pp = tmp_path / "_eos" / f"p{n[0]}.patch"
        pp.write_text(text)
        b = tmp_path / f"b{n[0]}.md"
        ref = f"`~/_eos/p{n[0]}.patch`" if name_patch else "(no patch)"
        b.write_text(f"#!queue model=m effort=high repo={repo_name}\n\n# T\n\n## G-LINES\n- apply {ref}\n\n"
                     f"## RULE #8\n{rule8}\n\n## DRY RUN (pasted)\n- nothing\n\n## STOP\n(a) x\n")
        return b
    return brief, config


def _sit(problems):
    return [p for p in problems if p.startswith("SITSTR")]


def _said(said):
    return [s for s in said if s.startswith("SITSTR")][0]


def test_ss1_added_phrase_word_quoted_by_a_sit_refuses(ss):
    brief, _ = ss
    problems, _ = prefire.dry_floor_judge(brief(ADD_PHRASE))
    sit = _sit(problems)
    assert any("SITSTR ❌ PREFIRE-SIT-STRING-GREP" in p and "sit/integration/summary.integration.test.tsx" in p
               for p in sit), problems
    assert not any("plain.integration" in p or "meds.integration" in p for p in sit), sit
    assert not any("codes.integration" in p for p in sit), sit          # a lower-case quoted word: a code, not read


def test_ss2_named_under_rule8_passes(ss):
    brief, _ = ss
    problems, said = prefire.dry_floor_judge(brief(ADD_PHRASE, BOTH_NAMED))
    assert _sit(problems) == [], problems
    assert "✅ PREFIRE-SIT-STRING-GREP" in _said(said) and "2 file(s) hold one" in _said(said), said


def test_ss3_jsx_text_is_read(ss):
    brief, _ = ss
    problems, _ = prefire.dry_floor_judge(brief(JSX))
    assert any("meds.integration.test.tsx" in p for p in _sit(problems)), problems


def test_ss4_not_rendered_words(ss):
    assert prefire._floor_rendered("src/p/A.tsx", "  <div className=\"flex gap-2\" data-x='Patient'>{x}</div>") == []
    assert prefire._floor_rendered("src/p/A.tsx", "  title='lower case words'") == []
    assert prefire._floor_rendered("src/lib/x.ts", "// No allergies recorded") == []
    assert prefire._floor_rendered("src/lib/x.ts", "import a from 'No Such Words';") == []
    assert prefire._floor_rendered("src/lib/x.ts", "  t: 'No allergies recorded',") == ["No allergies recorded"]
    assert prefire._floor_rendered("src/lib/x.ts", "  return <h2>Allergies</h2>;") == []        # not a JSX file
    assert prefire._floor_rendered("src/p/A.tsx", "  return <h2>Allergies</h2>;") == ["Allergies"]
    assert prefire._floor_rendered("src/p/A.tsx", "  if (a > b && c < d) return;") == []
    brief, _ = ss
    problems, said = prefire.dry_floor_judge(brief(patch("src/lib/q.ts", "const a = 'x';", "const a = 'y-z';")))
    assert _sit(problems) == [] and "changes no rendered words" in _said(said), said


def test_ss5_too_common_is_said(ss):
    brief, config = ss
    config(sit_string_max_hits=1)
    text = patch("src/lib/avs/format.ts", "  none: 'No known allergies',", "  none: 'Visit notes here',")
    problems, said = prefire.dry_floor_judge(brief(text, BOTH_NAMED))
    assert _sit(problems) == [], problems
    assert "too common (> sit_string_max_hits 1)" in _said(said) and "'Notes' in 2" in _said(said), said


def test_ss6_not_judged(ss, monkeypatch):
    brief, _ = ss
    assert prefire.dry_floor_judge(brief(ADD_PHRASE, repo_name="bare")) == ([], [])
    problems, said = prefire.dry_floor_judge(brief(ADD_PHRASE, name_patch=False))
    assert problems == [] and "not judged" in said[0]
    monkeypatch.setenv("PREFIRE_SIT_STRINGS", "off")
    problems, said = prefire.dry_floor_judge(brief(ADD_PHRASE))
    assert _sit(problems) == [] and any("PREFIRE_SIT_STRINGS=off" in s for s in said)
    monkeypatch.setenv("PREFIRE_DRY_FLOOR", "off")
    assert prefire.dry_floor_judge(brief(ADD_PHRASE)) == ([], ["FLOOR — skipped: PREFIRE_DRY_FLOOR=off"])


def test_ss7_check_runs_the_floor_only_at_enqueue(ss, monkeypatch):
    brief, _ = ss
    b = brief(ADD_PHRASE)
    monkeypatch.setattr(prefire, "dry_floor_judge", lambda f: (["FLOOR ❌ sentinel"], []))
    assert "FLOOR ❌ sentinel" not in prefire.check(b)
    assert "FLOOR ❌ sentinel" in prefire.check(b, enqueue=True)


def test_ss8_shipped_config():
    shipped = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text())["repos"]
    assert shipped["clinical-mp"]["sit_string_roots"] == ["sit"]
    assert "sit_string_roots" not in shipped["orchestrator"]
