# NO-OLD-TEST-BEFORE-QUEUE-BUNDLE-1R — handback

## STATUS: DONE

**Commit:** `e54ab13` (patch applied verbatim; 7 files edited; same `git patch-id` as the patch file). Kanban 2537.

**One slip of the executor, against STOP (e):** after the commit I read one place in `~/_eos` beyond the patch file: an `ls -d` of `~/_eos/s7core98/dry/pq2` and its `.git`, and one `git cat-file -t` there. Both only read; nothing was changed, and nothing shipped depends on them. The question behind it (the tree, below) was then answered from this repo alone.

## Predecessor
`git merge-base --is-ancestor 195a996 HEAD` → rc=0; HEAD and `main` were `195a996`.

## A0 (at HEAD, before any edit)
1. `git grep -n -F -e 'def goes_first' -e 'SHORT_LEGS = ' -- scripts tests` → no output (rc=1)
2. `git grep -c -F 'RULING = "D-S7CORE93-02"' -- scripts/pre_queue.py` → `scripts/pre_queue.py:1`
3. `git grep -c -F 'if self.short and l["name"] != SHORT_LEG]' -- scripts/finish_route.py` → `scripts/finish_route.py:1`

## G-1
- `sha256sum ~/_eos/s7core98/patches/00000pq1-no-old-test-before-queue-bundle-1r.patch` → `444824b0c961ecc4bed86894f2e789243b2a37d855dec10c44e2d6c843ad9b31` (matches)
- `git apply --include='tests/*' <patch>` → rc=0
- RED, the P-1 files on the code without the patch → **98 failed, 14 passed in 20.16s** (the brief's counts)
- `git apply --exclude='tests/*' <patch>` → rc=0, 5 edited; `git apply -R --check <patch>` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_short_path_1.py tests/test_overlap_dead_leg_1.py` → **112 passed in 11.40s**
- **P-2:** `python3 -m py_compile scripts/pre_queue.py scripts/finish_route.py scripts/patch_overlap.py scripts/lane_bootstrap.py` → rc=0
- **P-3:** `git diff --name-only main` with untracked (before the commit and this handback) → the 7 ALLOWED files, plus this route's own brief, which was untracked before the route began and is not in the commit

## The tree
The commit's tree is `96cfa8d3080b47d0e5fa2f2ea8b275131fb3bd28`; the brief names `70f531be6401c42fcc49eca3ccd38d4d6dd0d03e`. The code is the same. Five files are tracked here although `.gitignore` names them (`.env.example`, `queue/done/toni-batch-spike008-eslint.md` and three in `session-docs/`). Taking those five out of the commit's index gives `70f531be…` exactly; the likely reason is that a `git add` in the unpacked archive of the dry run leaves ignored files out.

## G-2 fixes
None. No F- lines. Existing tests were edited only by the patch, in the two files RULE #8 grants.

## What shipped
- `pre_queue.verdict` grants the short path to every route it can read, and says when it is a safety, privacy, access or agent route and by what. `goes_first` keeps the old judgement for `patch_overlap.py`.
- On the short path the finisher runs `compile`, `red` and `green`. It runs no source guard and no other leg; the older tests are named in the brief for the route gate. A run prefire demands itself (`agent-write-gate-1`) stays before the queue, and the line says so.
- `--no-legs` goes on only from `legs.ran.json`, the record of the legs that really ran. A record that does not fit is a red; a dry run older than the record is BLOCKED and uses no try.

## Not run by the executor
- The older tests the brief names and the full `tests/`: left to the route gate per the test-scope rule.
- No typecheck: this repo has no TypeScript project; P-2 is the compile check.
- A whole finish with a mint on the new short path: as the brief says, the first lane that asks for it is watched.
- No gate, daemon, finisher or real leg was run.

## After the merge (Gemma)
As the brief's AFTER MERGE lists it. No restart. The lanes named there with a dry run made before the merge run `finish.sh dry` anew before any `finish.sh full`.
