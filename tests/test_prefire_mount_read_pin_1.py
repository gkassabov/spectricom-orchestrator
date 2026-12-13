"""[PREFIRE-MOUNT-READ-PIN-1] L-801 (apgc FAIL(product) 2026-12-13: a new card read on page mount and broke the page
test's one-Basic-search pin); S7-CORE-82 retro dream candidate "mount-read pins"; RA-3 (George 2026-11-28 10:13 ET
"yes on ra 1-8": a change that only adds a check).

At enqueue prefire finds the non-test source files a brief's patch gives a new read call (`mount_read_pins.calls`),
then the files that reach them (patched files whose added import lines name one; source files importing one at the
merge target), then the tests under `mount_read_pins.roots` that import one of those, name the call and count calls;
each such test is named in the '## DRY RUN (pasted)' block — it ran on the patched tree.
  MR-1  a new card with a read, imported by a patched page ⇒ "MOUNT ❌ PREFIRE-MOUNT-READ-PIN" naming the page test
        that spies the call and counts it; a page test that counts nothing is not asked for
  MR-2  that test named in the DRY RUN block ⇒ no problem, a "✅" summary
  MR-3  one hop at the merge target: a hook gains a read; the panel importing it at main reaches it; the panel's
        counting test is asked for
  MR-4  a moved call (as many removed as added) is no new read
  MR-5  a reader reaching more files than max_files is set aside: too wide to judge, said, no problem
  MR-6  a malformed key fails closed; PREFIRE_MOUNT_READS=off skips it, said
  MR-7  the shipped config: clinical-mp reads searchResources under src, client medplum; orchestrator has no key
  MR-8  a new call handing a configured client to a read-verb helper (`readPracticeAgents(medplum, …)`, apgc) is a
        read too; a writer helper (`askProvenanceStamp(medplum, …)`) is not
  MR-9  a read added in a store module (not a component or hook file — `readers` globs) is no mount read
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
    "src/pages/admin/SettingsPage.tsx": "import { Form } from './Form';\nexport function SettingsPage() {\n  return <Form />;\n}\n",
    "src/pages/admin/Form.tsx": "export function Form() {\n  return null;\n}\n",
    "src/pages/admin/__tests__/SettingsPage.test.tsx":
        ("import { SettingsPage } from '../SettingsPage';\nconst search = vi.spyOn(medplum, 'searchResources');\n"
         "it('one', () => expect(search.mock.calls.filter(([t]) => t === 'Basic')).toHaveLength(1));\n"),
    "src/pages/admin/__tests__/SettingsPlain.test.tsx":
        "import { SettingsPage } from '../SettingsPage';\nit('r', () => render(<SettingsPage />));\n",
    "src/lib/prefs/use-prefs.ts": "export function usePrefs() {\n  return medplum.readResource('Basic', 'x');\n}\n",
    "src/pages/admin/PrefsPanel.tsx": "import { usePrefs } from '../../lib/prefs/use-prefs';\nexport function PrefsPanel() {\n  usePrefs();\n}\n",
    "src/pages/admin/__tests__/PrefsPanel.test.tsx":
        ("import { PrefsPanel } from '../PrefsPanel';\n"
         "it('two', () => expect(medplum.searchResources).toHaveBeenCalledTimes(2));\n"),
}

NEW_CARD = ("diff --git a/src/pages/admin/NewCard.tsx b/src/pages/admin/NewCard.tsx\nnew file mode 100644\n"
            "--- /dev/null\n+++ b/src/pages/admin/NewCard.tsx\n@@ -0,0 +1,3 @@\n+export function NewCard() {\n"
            "+  medplum.searchResources('Basic', { code: 'x' });\n+}\n"
            "diff --git a/src/pages/admin/SettingsPage.tsx b/src/pages/admin/SettingsPage.tsx\n"
            "--- a/src/pages/admin/SettingsPage.tsx\n+++ b/src/pages/admin/SettingsPage.tsx\n@@ -1,1 +1,2 @@\n"
            " import { Form } from './Form';\n+import { NewCard } from './NewCard';\n")
HOOK = ("diff --git a/src/lib/prefs/use-prefs.ts b/src/lib/prefs/use-prefs.ts\n--- a/src/lib/prefs/use-prefs.ts\n"
        "+++ b/src/lib/prefs/use-prefs.ts\n@@ -1,2 +1,3 @@\n export function usePrefs() {\n"
        "+  medplum.searchResources('Basic', {});\n   return medplum.readResource('Basic', 'x');\n")
MOVED = ("diff --git a/src/lib/prefs/use-prefs.ts b/src/lib/prefs/use-prefs.ts\n--- a/src/lib/prefs/use-prefs.ts\n"
         "+++ b/src/lib/prefs/use-prefs.ts\n@@ -1,2 +1,2 @@\n export function usePrefs() {\n"
         "-  return medplum.readResource('Basic', 'x');\n+  return  medplum.readResource('Basic', 'y');\n")


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def mr(tmp_path, monkeypatch):
    repo = tmp_path / "cmp"
    for p, t in FILES.items():
        (repo / p).parent.mkdir(parents=True, exist_ok=True)
        (repo / p).write_text(t)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "base")
    cfg = tmp_path / "repos.yaml"

    def config(pins=None):
        pins = pins if pins is not None else {"calls": ["searchResources", "readResource"], "roots": ["src"]}
        cfg.write_text(yaml.safe_dump({"repos": {"clinical-mp": {"project_dir": str(repo), "merge_target": "main",
                                                                 "mount_read_pins": pins}}}))
        prefire._floor_cache.clear()
    config()
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.setenv("HOME", str(tmp_path))
    for env in ("PREFIRE_DRY_FLOOR", "PREFIRE_SIT_STRINGS", "PREFIRE_SCAN_LITERALS", "PREFIRE_MOUNT_READS"):
        monkeypatch.delenv(env, raising=False)
    (tmp_path / "_eos").mkdir()
    n = [0]

    def brief(text: str, dry: str = "- nothing") -> Path:
        n[0] += 1
        pp = tmp_path / "_eos" / f"p{n[0]}.patch"
        pp.write_text(text)
        b = tmp_path / f"b{n[0]}.md"
        b.write_text(f"#!queue model=m effort=high repo=clinical-mp\n\n# T\n\n## G-LINES\n- apply `~/_eos/p{n[0]}.patch`\n\n"
                     f"## RULE #8\nNo grant.\n\n## DRY RUN (pasted)\n{dry}\n\n## STOP\n(a) x\n")
        return b
    return brief, config


def _mount(problems):
    return [p for p in problems if p.startswith("MOUNT")]


def _said(said):
    return [s for s in said if s.startswith("MOUNT")][0]


def test_mr1_new_card_on_a_page_with_a_count_pin_refuses(mr):
    brief, _ = mr
    problems, _ = prefire.dry_floor_judge(brief(NEW_CARD))
    m = _mount(problems)
    assert len(m) == 1 and "MOUNT ❌ PREFIRE-MOUNT-READ-PIN" in m[0], problems
    assert "src/pages/admin/__tests__/SettingsPage.test.tsx" in m[0] and "searchResources" in m[0]
    assert "src/pages/admin/NewCard.tsx" in m[0]


def test_mr2_run_in_the_dry_run_passes(mr):
    brief, _ = mr
    dry = "- `npx --no-install vitest run src/pages/admin/__tests__/SettingsPage.test.tsx` → exit 0 (3 passed)"
    problems, said = prefire.dry_floor_judge(brief(NEW_CARD, dry))
    assert _mount(problems) == []
    assert "✅ PREFIRE-MOUNT-READ-PIN" in _said(said) and "1 count calls" in _said(said), said


def test_mr3_one_hop_at_the_merge_target(mr):
    brief, _ = mr
    problems, _ = prefire.dry_floor_judge(brief(HOOK))
    m = _mount(problems)
    assert len(m) == 1 and "src/pages/admin/__tests__/PrefsPanel.test.tsx" in m[0], problems
    assert "src/lib/prefs/use-prefs.ts" in m[0]


def test_mr4_a_moved_call_is_no_new_read(mr):
    brief, _ = mr
    problems, said = prefire.dry_floor_judge(brief(MOVED))
    assert _mount(problems) == [] and "adds no" in _said(said), said


def test_mr9_a_store_module_gaining_a_read_is_no_mount(mr):
    brief, _ = mr
    store = HOOK.replace("src/lib/prefs/use-prefs.ts", "src/lib/prefs/prefs-store.ts")
    problems, said = prefire.dry_floor_judge(brief(store))
    assert _mount(problems) == [] and "adds no" in _said(said), said


def test_mr5_too_wide_is_said(mr):
    brief, config = mr
    config({"calls": ["searchResources"], "roots": ["src"], "max_files": 1})
    problems, said = prefire.dry_floor_judge(brief(NEW_CARD))
    assert _mount(problems) == [] and "too wide to judge" in _said(said), said


def test_mr6_malformed_and_off(mr, monkeypatch):
    brief, config = mr
    config({"calls": ["not a name"], "roots": ["src"]})
    assert any("MOUNT ❌" in p and "fails closed" in p for p in prefire.dry_floor_judge(brief(NEW_CARD))[0])
    config()
    monkeypatch.setenv("PREFIRE_MOUNT_READS", "off")
    problems, said = prefire.dry_floor_judge(brief(NEW_CARD))
    assert _mount(problems) == [] and any("PREFIRE_MOUNT_READS=off" in s for s in said)


def test_mr8_a_helper_handed_the_client_is_a_read(mr):
    brief, config = mr
    card = NEW_CARD.replace("+  medplum.searchResources('Basic', { code: 'x' });\n",
                            "+  useEffect(() => { readPracticeAgents(medplum, { reference: ref }); }, []);\n")
    problems, _ = prefire.dry_floor_judge(brief(card))
    assert _mount(problems) == [], problems                     # no client_args configured: a helper is not read
    config({"calls": ["searchResources", "readResource"], "roots": ["src"], "client_args": ["medplum"]})
    m = _mount(prefire.dry_floor_judge(brief(card))[0])
    assert len(m) == 1 and "SettingsPage.test.tsx" in m[0] and "readPracticeAgents(medplum…)" in m[0], m
    assert "names searchResources" in m[0]
    writer = card.replace("readPracticeAgents(medplum", "askProvenanceStamp(medplum")
    problems, said = prefire.dry_floor_judge(brief(writer))
    assert _mount(problems) == [] and "adds no" in _said(said), said   # a writer helper is not a read


def test_mr7_shipped_config():
    shipped = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text())["repos"]
    pins = shipped["clinical-mp"]["mount_read_pins"]
    assert "searchResources" in pins["calls"] and pins["roots"] == ["src"] and pins["client_args"] == ["medplum"]
    assert "mount_read_pins" not in shipped["orchestrator"]
