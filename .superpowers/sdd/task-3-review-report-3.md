# Task 3 final independent review

## Verdict

- Specification compliance: **PASS**
- Code quality: **PASS**
- Critical: **0**
- Important: **0**
- Minor: **0**
- Immutable diff SHA-256: `1E1E8A53BADA04355EABE06AC73231B834529C79269DBC0CAD2D41F8DE2A4AEB`
- Frozen candidate: `C:\Users\qwert147\AppData\Local\Temp\codex-workflow-sdd-20260724-task3-review3\task-3-head-review3-clean`
- Baseline: `C:\Users\qwert147\AppData\Local\Temp\codex-workflow-sdd-20260724-review7\task-2-head-review7-clean`

All four Important findings from review 2 are closed. I found no new Critical,
Important, or Minor defect in the frozen Task 3 candidate.

## Findings

### Critical

None.

### Important

None.

### Minor

None.

## Review-2 closure

### 1. Segment-plan visual approval lock — CLOSED

Relevant implementation:

- `ai_manga_workflow/services/stages.py:377-415`
- `ai_manga_workflow/services/stages.py:1272-1282`
- `ai_manga_workflow/services/stages.py:1628`

For `segment_plan`, preparation now adds the complete exact `VISUAL_GATE`
artifact set to the run's `locked_input_artifact_ids` and
`locked_input_hashes`. This includes every reviewed `VISUAL_ASSET`, not merely
the script and visual catalog. Normal completion rehashes the lock before use,
and the store commit rechecks the same hashes inside the transaction.

Fresh focused test:

```text
test_segment_plan_rejects_visual_tamper_after_prepare_atomically
PASS
```

It changes an approved visual asset after prepare and proves
`TASK_PACKET_STALE`, zero completion events, zero segment projections, unchanged
episode order, and no formal segment plan.

I also independently exercised the harder publication-gap variant:

1. Complete a valid segment plan while interrupting event publication after
   formal files move.
2. Change an approved visual asset.
3. Retry the same completion command.

Observed:

```text
TASK_PACKET_STALE: locked input changed during completion recovery
completion events: 0
segments: []
episode segment_order: []
pending intent retained: true
```

Thus both ordinary completion and recovery atomically reject approval-byte
changes.

### 2. Segment-first and complete-episode STORYBOARD_GATE consumption — CLOSED

Relevant implementation:

- `ai_manga_workflow/services/stages.py:102-177`
- `ai_manga_workflow/services/seedance.py:156-238`

Gate resolution now:

1. Prefers the current segment-scoped `STORYBOARD_GATE`.
2. Falls back to the parent episode gate only when every active ordered segment
   has exactly the current `STORYBOARD`, `ANIMATIC`, and
   `STORYBOARD_REVIEW`.
3. Compares artifact identities with the exact current registered set and
   rehashes every reviewed artifact before use.

Fresh focused tests:

```text
test_episode_storyboard_gate_authorizes_segment_consumers
PASS

test_episode_storyboard_gate_rejects_missing_active_segment
PASS
```

The positive test proves both `seedance_review` preparation and Seedance package
creation from an episode approval. The negative test proves an episode PASS is
atomically rejected when a second active segment lacks its required triple.

I additionally built a two-segment episode with complete current storyboard,
animatic, and review triples for both segments, recorded one episode approval,
then prepared `seedance_review` and built/prechecked packages for both segments.

Observed:

```text
seg-001 seedance_review/package/precheck: PASS
seg-002 seedance_review/package/precheck: PASS
store.validate(): PASS
```

This confirms multi-segment completeness and exact current-fact selection, not
only the one-segment fallback.

### 3. Version-safe animatic and Seedance regeneration — CLOSED

Relevant implementation:

- `ai_manga_workflow/services/storyboards.py:535-598`
- `ai_manga_workflow/services/seedance.py:53-118`
- `ai_manga_workflow/services/seedance.py:859-920`

Animatic v1 retains the required `animatic.mp4` path. Later immutable versions
use `animatic.vNN.mp4`. Seedance package v1 retains the required segment package
root; later versions use a versioned `vNN/` package root containing exactly the
six declared files.

Both builders now distinguish:

- a current registered artifact, which blocks a duplicate new build;
- stale/superseded immutable history, which does not block a valid revision;
- an occupied next-version orphan destination, which conflicts safely.

The focused revision test passes and proves v2 paths, old animatic/package bytes
unchanged, old animatic stale, current package precheck valid, and
`store.validate()` valid.

I independently exercised v2 publication-gap recovery and semantic replay for
both builders on top of existing v1 history:

```text
animatic recovery path:
episodes/ep001/04_storyboards/seg-001/animatic.v02.mp4
animatic same-command replay: identical result
animatic events after replay: 3

package recovery root:
episodes/ep001/05_seedance_tasks/seg-001/v02
package same-command replay: identical result
package events after replay: 2

current animatics: exactly [(2, animatic.v02.mp4)]
current Seedance tasks: exactly [(2, .../v02)]
old animatic status: STALE
old Seedance task status: STALE
old animatic bytes unchanged: true
old six package files unchanged: true
current package precheck: PASS
store.validate(): PASS
```

Recovery, replay idempotency, immutable history, and single-current semantics
therefore remain intact for revised outputs.

### 4. Focused regression coverage — CLOSED

The focused file now has 57 tests. Four new end-to-end regressions cover the
review-2 gaps:

- visual tampering in the segment-plan prepare/complete window;
- valid episode storyboard approval consumption;
- incomplete multi-segment episode approval rejection;
- storyboard revision followed by versioned animatic/package v2 while v1 bytes
  remain valid.

Existing recovery and replay tests remain green according to the supplied fresh
57-test/full-suite evidence. The independent review additionally tested the v2
recovery/replay combination directly, as recorded above.

## Specification and safety boundary

The Task 3 contracts remain satisfied:

- legal/illegal panel counts, durations, beats, continuity, and approved assets;
- one canonical versioned visual catalog/asset bijection;
- exact sequential storyboard panel identity and formal hash binding;
- real local FFmpeg silent animatic using `-an`;
- native `audio_intent.mode == "native_audio_video"` with all four non-empty
  audio intent fields;
- exact no-text hard-negative substring;
- deterministic, exact-six, hash-bound Seedance package precheck;
- command replay conflicts on changed semantic payload and does not duplicate
  events or versions;
- formal files, gate facts, and locked inputs rehashed before replay/use.

Fresh boundary scans of the affected kernel/services found:

- no real generation or Seedance API integration;
- no login, credential, upload/download, polling, database, GUI, editing,
  publishing, or independent TTS integration;
- no SRT/subtitle generation;
- only the explicit operator-guide statement that external import is manual and
  subtitles/independent TTS are forbidden.

The runtime still rejects `candidate_label`, and the only `.srt` occurrence in
the focused tests is an adversarial package-tamper fixture that precheck rejects.

## Verification

The supplied fresh evidence was:

```text
Task 3: 57 passed
Task 2 regression selection: 112 passed
Full suite: 169 passed
Affected-file Ruff: passed
compileall: passed
```

Independent review checks:

```text
Four new review-2 closure tests:
4 passed, 53 deselected

Affected-file Ruff:
All checks passed!

Custom two-segment episode approval/consumer flow:
PASS

Custom segment-plan publication-gap then visual tamper:
atomically rejected, zero events/projections

Custom animatic/package v2 publication-gap recovery and replay:
PASS; old bytes unchanged; one current artifact each; store valid
```

The full suite was not redundantly rerun during this independent review because
the main-agent frozen-snapshot evidence already included a fresh 169-pass run.
No candidate source file was modified.

## Final conclusion

Task 3 is ready to accept. The review-2 four-Important gate is fully cleared:
Critical `0`, Important `0`, Minor `0`.
