# ORCH-QUEUE-STEM-CLASS-BUNDLE-1 — handback

## STATUS: DONE

Commit: `2e02f74` (on `orch-orch-00000qsc1-orch-queue-stem-class-bundle-1`, parent `50ffe84`). The saved patch was applied verbatim with no G-2 fixes.

## Predecessor
`git merge-base --is-ancestor e0453b2 HEAD` → rc 0.

## A0 · as built (at HEAD `50ffe84`, before any edit)
1. `git grep -n -E "QUEUE-STEM-CLASS|stem_class_judge|stem_classes" -- prefire.py config/repos.yaml` → no output.
2. `git grep -n -F 'def queue_order_key(filepath) -> tuple[int, str]:' -- prefire.py` → `prefire.py:2339:def queue_order_key(filepath) -> tuple[int, str]:` (one line).
3. `git grep -n -F '        failures += queue_overlap_judge(filepath)[0]' -- prefire.py` → `prefire.py:4435:        failures += queue_overlap_judge(filepath)[0]                    # QOVL [QUEUE-OVERLAP-1] at enqueue only` (one line). The dry run recorded `:4108` at `e0453b2`. The line moved after PSC1 and later merges. The predicate asks for one line, and it is one line.
4. `git grep -n -F '    if sys.argv[1:2] == ["--queue-overlap"]:' -- prefire.py` → `prefire.py:4849:    if sys.argv[1:2] == ["--queue-overlap"]:                            # [QUEUE-OVERLAP-REPORT-1] read-only` (one line).

## G-1
- `sha256sum ~/_eos/s7core83/patches/orch-queue-stem-class-1.patch` → `662cefe1b821b815b42f3077e15c24f9923e2439775b705094b4f1e0df068935` (matches).
- `git apply --include='tests/*'` → rc 0. RED: `python3 -m pytest -q tests/test_queue_stem_class_1.py` → `1 error in 0.15s` (collection error `KeyError: 'stem_classes'`).
- `git apply -R --include='tests/*'` → rc 0; `git apply <patch>` (3 files) → rc 0; `git apply -R --check <patch>` → rc 0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_queue_stem_class_1.py` → `7 passed in 0.15s`.
- **P-2:** `python3 -m pytest -q tests/test_stem_tier_order_1.py tests/test_queue_wait_1.py` → `19 passed in 0.55s` (unedited).
- **P-3:** `python3 -m py_compile prefire.py` → rc 0.
- **P-4:** `git diff --stat main` → `config/repos.yaml | 14`, `prefire.py | 149`, `tests/test_queue_stem_class_1.py | 113`; 3 files changed, 276 insertions(+). Only ALLOWED FILES are listed.

## G-2 fixes
None.

## Tests run
Only the test files the P-lines name: the new file, plus the two unedited P-2 files. I did not run a full suite or a baseline, as the brief's test scope says.
