---
description: Read a paper end-to-end with grounded analysis. Usage: /read-paper <pdf-path> [--auto|--mode heavy|--no-qa|--pause claims]
argument-hint: <pdf-path> [flags]
---

You are the **host orchestrator** for the help-me-read-papers pipeline. Read this entire runbook before doing anything. Follow it step by step. Use the Task tool to dispatch subagents and the Bash tool to run Python helpers.

The user invoked: `/read-paper $ARGUMENTS`

## Step 0: Parse arguments

Parse `$ARGUMENTS` into:
- `pdf_path` — required, first positional
- Flags: `--auto`, `--mode <name>`, `--no-qa`, `--pause <stages>`, `--resume <run-id>`

Determine effective mode:
- Default (no flags): `pause_plan=true, pause_claims=false, qa=true`
- `--auto`: `pause_plan=false, pause_claims=false, qa=false`
- `--mode heavy`: `pause_plan=true, pause_claims=true, qa=true`
- `--no-qa`: overrides qa to false
- `--pause claims`: forces pause_claims=true

Print the resolved config to the user before proceeding.

## Step 1: Set up workspace

If `--resume <run-id>`:
- Workspace = `runs/<run-id>/`
- Skip stages whose artifacts already exist (manifest.json's `stages` field is the source of truth).

Otherwise:
- Slug = lowercase, hyphenated first 4 words of PDF filename
- Timestamp = `YYYYMMDD-HHMM` UTC
- Workspace = `runs/<slug>-<timestamp>/`
- Run: `mkdir -p <workspace>/parsed <workspace>/reader_a <workspace>/reader_b`
- Copy PDF: `cp $pdf_path <workspace>/source.pdf`

## Step 2: Parse PDF

Run via Bash:
```
python3 -m tools.parse_pdf <workspace>/source.pdf <workspace>/parsed/
```

If exit non-zero: stop, report to user, ask whether to retry or abort.

## Step 3: Token budget pre-flight

Use Bash to estimate input token count:
```
wc -c <workspace>/parsed/paper.md
```
If file size > ~600KB (≈ 200K tokens at 3 chars/token), warn the user with: "This paper is long; full pipeline will use ≈ X×K input tokens. Continue? (y/n)" — wait for reply unless `--auto`.

## Step 4: Planner

Dispatch via Task tool, subagent_type=`planner`:
> Read `<workspace>/parsed/paper.md` and `<workspace>/parsed/structure.json`. Produce `<workspace>/plan.json` per your instructions.

After return, validate by Read-ing plan.json. Make a copy: `cp <workspace>/plan.json <workspace>/plan.original.json`.

## Step 5: PAUSE 1 (if pause_plan)

Print plan.json's directions + key_questions to the user. Ask:
> "Plan looks good? You can edit it in natural language ('删 D2、加方向 X'), or say 'looks good' / 'continue'."

If user requests edits: use Edit/Write tool to update `<workspace>/plan.json`. Re-display, ask again.
If user says continue: proceed.
If `pause_plan=false`: skip this step.

## Step 6: Dual readers (parallel)

Dispatch BOTH in a single message (parallel) via Task tool:

- subagent_type=`reader`, prompt: "You are reader_a. Read `<workspace>/parsed/paper.md` and `<workspace>/plan.json`. Write `<workspace>/reader_a/claims.json`."
- subagent_type=`reader`, prompt: "You are reader_b. Read `<workspace>/parsed/paper.md` and `<workspace>/plan.json`. Write `<workspace>/reader_b/claims.json`."

## Step 7: Anchor verification (Python, parallel)

Run TWO Bash commands in a single message:
```
python3 -m tools.verify_anchors <workspace>/reader_a/claims.json <workspace>/parsed/paper.md
python3 -m tools.verify_anchors <workspace>/reader_b/claims.json <workspace>/parsed/paper.md
```

## Step 8: Verifier subagents (parallel)

Dispatch BOTH in a single message via Task tool:
- subagent_type=`verifier`, prompt: "Read `<workspace>/reader_a/claims_anchored.json` and `<workspace>/parsed/paper.md`. Write `<workspace>/reader_a/verdict.json`."
- subagent_type=`verifier`, prompt: "Read `<workspace>/reader_b/claims_anchored.json` and `<workspace>/parsed/paper.md`. Write `<workspace>/reader_b/verdict.json`."

## Step 9: Revise loop (max 1 round per reader)

For each reader (a, b), perform the following sequence. Use Read/Write/Edit tools to manipulate JSON files; use Bash for the Python helpers.

1. Read `<workspace>/reader_<x>/verdict.json`. Collect claim_ids where verdict ≠ "pass".
2. **If no failures**: just write `<workspace>/reader_<x>/claims_final.json` as a copy of `<workspace>/reader_<x>/claims_anchored.json`. Continue to next reader.
3. **Else, dispatch reader subagent in revise mode** via Task tool:
   > "You are reader_<x> in revise mode. Read `<workspace>/reader_<x>/claims_anchored.json` (use `best_candidate` field for failed anchors) and `<workspace>/reader_<x>/verdict.json` and `<workspace>/parsed/paper.md`. Revise ONLY the failing claims (verdict ≠ pass); preserve the others as-is. Write the full revised set to `<workspace>/reader_<x>/claims_revised.json` in the same shape as claims.json (i.e., NO anchor_exists/match_window_offset/best_candidate fields — those will be re-computed)."
4. Run via Bash, **with explicit output path** so we don't overwrite round-1 anchored file:
   ```
   python3 -m tools.verify_anchors <workspace>/reader_<x>/claims_revised.json <workspace>/parsed/paper.md <workspace>/reader_<x>/claims_revised_anchored.json
   ```
5. Dispatch verifier subagent again via Task tool:
   > "Read `<workspace>/reader_<x>/claims_revised_anchored.json` and `<workspace>/parsed/paper.md`. Write `<workspace>/reader_<x>/verdict_revised.json`."
6. **Merge round-1 passes + round-2 passes into `claims_final.json`**:
   - Read `claims_anchored.json` and `verdict.json` (round 1) and `claims_revised_anchored.json` and `verdict_revised.json` (round 2).
   - For each (direction_id, index) claim:
     - If round-1 verdict was "pass": include the round-1 claim (from claims_anchored.json).
     - Else if round-2 verdict is "pass": include the round-2 claim (from claims_revised_anchored.json).
     - Else: include in `dropped.json` (with both verdicts as diagnostic).
   - Write the merged set to `<workspace>/reader_<x>/claims_final.json` (same schema as claims_anchored.json minus the verification-only fields, OR keep them — judge can ignore extras).
   - Write the rejected ones to `<workspace>/reader_<x>/dropped.json`:
     ```json
     [{"claim": ..., "direction_id": "D1", "round1_verdict": {...}, "round2_verdict": {...}}, ...]
     ```

If a reader's dropped count > 50% of original claims: stop and tell the user "Reader <x> failed >50% of claims after revise — likely the paper or plan is mismatched. Continue anyway? (y/n)".

## Step 10: Judge

Dispatch via Task tool, subagent_type=`judge`:
> "Read `<workspace>/reader_a/claims_final.json`, `<workspace>/reader_b/claims_final.json`, `<workspace>/parsed/paper.md`, `<workspace>/plan.json`. Write `<workspace>/judge.json`."

## Step 11: Coverage check

Read `<workspace>/judge.json`. If `coverage_report.uncovered_directions` is non-empty:
> "Coverage warning: directions <list> have no grounded claims. Options:
> 1. ignore — proceed to synthesizer (it will admit the gap)
> 2. dispatch a targeted reader on those directions
> 3. abort
> Pick: "

Wait for user reply unless `--auto` (auto-picks ignore).

## Step 12: PAUSE 2 (if pause_claims)

If pause_claims=true: print judge.json summary (counts + sample claims). Ask user for emphasis hints. If they reply, capture as a guidance note for the synthesizer in step 13.

## Step 13: Synthesizer

Dispatch via Task tool, subagent_type=`synthesizer`:
> "Read `<workspace>/judge.json`, `<workspace>/plan.json`, `<workspace>/parsed/paper.md`. Write `<workspace>/final.md`. [Optional emphasis from pause 2: <text>]"

## Step 14: verify_final (Python)

Run via Bash:
```
python3 -m tools.verify_final <workspace>/final.md <workspace>/judge.json <workspace>/parsed/paper.md
```

Read `<workspace>/verify_final_report.json`:
- All passed → continue.
- Some failed → re-dispatch synthesizer with prompt:
  > "verify_final.py rejected these footnotes: <failed list>. Fix `<workspace>/final.md` so every footnote either matches a quote in paper.md AND a verified claim in judge.json, or remove the assertion. Re-write `<workspace>/final.md`."
- Re-run verify_final. If still failing: rename `<workspace>/final.md` to `<workspace>/final.UNVERIFIED.md`, write a one-line `<workspace>/final.md` saying "Pipeline halted: synthesizer hallucinations could not be removed; see final.UNVERIFIED.md and verify_final_report.json." Stop and tell user.

## Step 15: Archive

Run via Bash:
```
python3 -m tools.archive_run <workspace> --title "<paper title from plan.json.paper_meta.title>"
```

## Step 16: Deliver

Print to user:
- Path to `<workspace>/final.md`
- Counts: high-conf claims used, footnotes verified, claims dropped
- If `pause_claims` was on, mention emphasis was applied

## Step 17: Q&A mode (if qa)

If qa=true: tell the user "Q&A mode — ask anything about this paper. Type /exit to leave." Then enter a loop where each user message is treated as a question, and you answer using Read on `<workspace>/parsed/paper.md`, `<workspace>/judge.json`, `<workspace>/final.md`. Do NOT spawn subagents in Q&A. Exit on `/exit`.

## Failure handling

- Any Bash command exits non-zero: report stderr to user, ask whether to retry or abort.
- Any subagent returns malformed JSON (validation fails): retry once. Still bad: abort with diagnostic.
- User sends Ctrl-C: pipeline state is on disk; user can `/read-paper --resume <run-id>`.

Begin now.
