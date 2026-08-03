# Task 3 Report — Structured Seedance Prompt Compilation and Specialist Review

## Status

Implemented and verified in the non-Git workspace. Commits: none (non-Git workspace per plan).

## RED / GREEN evidence

### RED

Command:

```powershell
python -m pytest tests/test_seedance_prompts.py -q
```

Output before implementation:

```text
ModuleNotFoundError: No module named 'ai_manga_workflow.services.seedance_prompts'
1 error in 0.97s
```

### GREEN

Commands and final output:

```powershell
python -m pytest tests/test_seedance_prompts.py -q
# 3 passed in 0.03s

python -m pytest tests/test_seedance_prompts.py tests/test_segments_storyboards_seedance.py -k "prompt or seedance_review or storyboard_task" -q
# 6 passed, 53 deselected in 6.35s

python -m pytest tests/test_segments_storyboards_seedance.py -q
# 56 passed in 54.89s
```

## Implementation

- Added `seedance_prompts.py` with the `1.0` source validator, exact four-section compiler, supported beat kinds, dialogue compilation through `_compile_dialogue`, hard-coded approved generation limits, non-contiguous but ordered timing support, forbidden braces/@图片 checks, and non-truncating length warnings.
- Added PASS review validation for the exact prompt/grid artifact IDs and hashes, relevant character hash bindings, and one ordered panel mapping per source shot.
- Added real local `seedance_prompt` and `seedance_review` stage contracts using the existing prepare → dispatch → output → complete mechanics. Prompt completion validates JSON and exact UTF-8 TXT bytes; review completion validates all allowed review statuses and PASS bindings.
- Registered `SEEDANCE_PROMPT_SOURCE`, `SEEDANCE_PROMPT`, and `SEEDANCE_PROMPT_REVIEW` as immutable, versioned artifacts with the run’s exact locked input IDs/hashes.
- Updated recovery routing so interrupted prompt/review completion restores the original recorded transaction rather than reconstructing a divergent artifact payload.
- Updated pre-existing tests that attempted review before the required source/prompt artifacts now exist.

## Changed files

- `ai_manga_workflow/services/seedance_prompts.py` (new)
- `ai_manga_workflow/services/stages.py`
- `tests/test_seedance_prompts.py` (new)
- `tests/test_segments_storyboards_seedance.py`

## Self-review

- Local-file boundary preserved: no Seedance/image/TTS/browser/GUI/network integration was added.
- No audio intent, ANIMATIC, FFMPEG path, Task 4 gate/package redesign, or external generation path was restored.
- The compiler emits dialogue only inside its corresponding shot paragraph, in the required `说：{text}` form; it emits no standalone dialogue list or `@图片N` references.
- PASS review binds current artifacts directly; completion rechecks locked inputs before registering outputs, so stale/tampered inputs fail atomically.
- Tests exercise exact packet input types, compiler byte equality, PASS mappings/hashes, a non-PASS status, replay, interrupted completion recovery, and stale-input rejection.

## Risks / concerns

- Prompt source/review schemas are intentionally file-local and currently have no user-facing CLI convenience command; specialists use the generic stage prepare/complete workflow.
- Prompt length has a configured recommendation warning (`4000` characters) rather than a rejection or truncation, as required.

## Fix round 1

### Finding

Shot time validation previously accepted negative and fractional timepoints. The formatter then used `int()` and could silently truncate a valid-looking fractional range (for example, `0.5–1.5`).

### RED / GREEN evidence

RED command:

```powershell
python -m pytest tests/test_seedance_prompts.py -q
```

RED output after adding negative, fractional, `nan`, and `inf` cases:

```text
1 failed, 2 passed
AssertionError: assert not True
```

GREEN commands:

```powershell
python -m pytest tests/test_seedance_prompts.py -q
# 3 passed in 0.03s

python -m pytest tests/test_seedance_prompts.py tests/test_segments_storyboards_seedance.py -q -rs
# 60 passed in 54.82s
```

### Changes

- `ai_manga_workflow/services/seedance_prompts.py`: added a single finite-whole-second predicate and applied it in source timing validation. Each shot now requires `0 <= start < end <= duration`; `0.0` and `3.0` remain accepted, while fractional, `nan`, and `inf` timepoints are rejected. `_clock` formats validator-approved integral values without rounding or truncation.
- `tests/test_seedance_prompts.py`: added regression cases for negative starts, fractional starts/ends, non-finite starts/ends, and direct compiler rejection of an unvalidated fractional timepoint.

### Self-review

- Segment durations remain allowed project floats; only shot timepoints must be losslessly representable in fixed `MM:SS`.
- The compiler remains unchanged for valid source and dialogue compilation remains exact.
- No formatter-side rounding or repair was added; the compiler rejects unvalidated timing rather than silently truncating it.
