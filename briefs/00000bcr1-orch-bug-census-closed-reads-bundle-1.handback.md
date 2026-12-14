## STATUS: DONE

# ORCH-BUG-CENSUS-CLOSED-READS-BUNDLE-1 — handback (Kanban 1733, 1734)

**Commit:** `560333f` — the saved patch applied verbatim: `scripts/bug_census.py` modified, `tests/test_bug_census_closed_reads_1.py` new.

## Predecessor
`git merge-base --is-ancestor 8e0fd35 HEAD` → exit 0.

## A0 (at HEAD `8e0fd35`, before any edit)
1. `git ls-files tests/test_bug_census_closed_reads_1.py` → no output.
2. `git grep -n -F '_AFTER = re.compile(r"^(?:/-?\d+)*\**\s*(%s)\b' -- scripts/bug_census.py` → `scripts/bug_census.py:89:_AFTER = re.compile(r"^(?:/-?\d+)*\**\s*(%s)\b(?!\s+(?!NOT\b)[A-Z]{3,})" % "|".join(CLASS_OF))` (one line).
3. `git grep -n -F 'words = _CELL_STATE.findall(c[col])' -- scripts/bug_census.py` → `scripts/bug_census.py:232:                words = _CELL_STATE.findall(c[col])` (one line).
4. `git grep -n -F 'def commit_names(config: Path, ids: list) -> dict:' -- scripts/bug_census.py` → `scripts/bug_census.py:266:def commit_names(config: Path, ids: list) -> dict:` (one line).

## G-1
- `sha256sum ~/_eos/s7core84/patches/orch-bug-census-closed-reads-1.patch` → `cba952b51bfd550ea6782eea7bc270fd176b546008e6c76ceb9923df571c36a5` (matches).
- RED (`git apply --include='tests/*'`, then `python3 -m pytest -q tests/test_bug_census_closed_reads_1.py` on main's script) → **3 failed, 1 passed in 0.30s** (BR-1, BR-2, BR-3 failed; BR-4 passed). This matches the brief's RED count.
- `git apply -R --include='tests/*'` → ok; `git apply <patch>` → 1 modified, 1 new; `git apply -R --check <patch>` → exit 0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_bug_census_closed_reads_1.py` → `4 passed in 0.26s`. I did not run `tests/test_bug_census_1.py` or `tests/test_bug_census_status_1.py` here. The fire prompt and CLAUDE.md (ORCH-LEAN-GATE-1) say to run only the test files this route adds or changes, and the pre-merge gate runs those two files unedited. Neither file was edited.
- **P-2:** not run here, for the same reason; the gate runs `tests/test_kanban_census_1.py`, `tests/test_kanban_census_cache_1.py`, `tests/test_flake_census_1.py` and `tests/test_canon_assert.py`. None of them was edited.
- **P-3:** `python3 -m py_compile scripts/bug_census.py tests/test_bug_census_closed_reads_1.py` → rc=0.
- **P-4:** `git diff --stat main` (after commit `560333f`) → `scripts/bug_census.py | 65 ++++++++++++++++--`, `tests/test_bug_census_closed_reads_1.py | 115 ++++++++++++++++` — 2 files, 176 insertions(+), 4 deletions(-). Only the ALLOWED files changed.

## G-2 fixes
None. The patch applied verbatim and nothing was re-derived.

## Safety
- No existing test was edited.
- No registry, Kanban or `state/bug-census-cache.json` was written.
- `queue_daemon.py` was not run and `.env` was not read.
- The census CLI was not run against the live registry.
