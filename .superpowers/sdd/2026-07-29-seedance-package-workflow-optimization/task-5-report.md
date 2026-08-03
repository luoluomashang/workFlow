# Task 5 Report: Caching, Invalidation, Validation, and Downstream Compatibility

## Status

PASS

Task 5 closes the event-authoritative dependency loop for storyboard,
Seedance prompt/review/task artifacts and preserves the real-media delivery
path. The repository remains local-only. No browser, GUI, database, external
generation/editing/TTS/publishing API, legacy compatibility layer, animatic,
or SRT behavior was added.

## RED

Two new behavior tests were run against the pre-fix implementation and
failed for the intended product reasons:

1. `test_seedance_artifacts_bind_only_their_exact_dependency_sets`
   - Expected the compiled prompt to bind its structured source plus the
     exact storyboard/grid/panel/segment/character inputs.
   - Expected prompt review to bind only source/prompt/grid/relevant
     characters.
   - Expected the lean task to bind only prompt/grid/relevant characters.
   - Failed because prompt omitted its source while review and task carried
     broader inputs.

2. `test_validate_reports_redraw_counter_and_duplicate_current_errors`
   - Constructed an event-valid project with negative redraw counters and
     two current grids for one segment.
   - Expected stable `REDRAW_COUNTER_INVALID` and
     `DUPLICATE_CURRENT_ARTIFACT` errors.
   - Failed because `ProjectStore.validate()` returned no errors for either
     condition.

An existing delivery validation test initially failed during baseline setup
because it constructed `SegmentManifest` with obsolete positional arguments.
It was changed to explicit keyword arguments; the corrected test passed
before production changes.

## GREEN

Focused GREEN evidence:

- Exact dependency provenance test: `1 passed`
- Redraw counter and duplicate-current validation test: `1 passed`
- Prompt-only revision test: `1 passed`
- Storyboard and prompt groups: `29 passed`
- Video and rough-cut group: `28 passed`
- Delivery group: `19 passed`
- Full-redraw replay plus rebuild-status spot check: `2 passed`

Final brief command:

```text
python -m pytest tests/test_storyboard_revisions.py tests/test_seedance_prompts.py tests/test_video_roughcut.py tests/test_delivery_e2e.py -q
........................................................................ [ 94%]
....                                                                     [100%]
76 passed in 224.82s (0:03:44)
```

No tests were skipped or marked xfail by this task.

## Implementation

### Exact dependency registration

- Seedance prompt/review preparation now includes only visual assets whose
  logical asset IDs are in the segment's `character_asset_ids`.
- The compiled `SEEDANCE_PROMPT` binds:
  - `SEEDANCE_PROMPT_SOURCE`
  - current `STORYBOARD`
  - ordered current `STORYBOARD_PANEL` artifacts
  - current `STORYBOARD_GRID`
  - current `SEGMENT_PLAN`
  - relevant current character `VISUAL_ASSET` artifacts
- `SEEDANCE_PROMPT_REVIEW` binds only:
  - prompt source
  - compiled prompt
  - grid
  - relevant characters
- `SEEDANCE_TASK` binds only:
  - approved compiled prompt
  - approved grid
  - relevant characters
- Gate evidence remains the exact five core artifact types plus relevant
  characters. Task provenance is an exact approved subset rather than a
  duplicate of the entire Gate evidence set.

The existing transitive artifact graph performs invalidation. No
directory-name or owner-wide invalidation was introduced. Consequently a
character replacement invalidates only artifacts that recorded that exact
character artifact ID/hash, and therefore only segments that referenced it.

### Invalidation and replay behavior

- Prompt-only revision preserves storyboard, panels, and grid with identical
  current artifact IDs and hashes.
- Prompt-only revision stales the old prompt review, human
  `STORYBOARD_GATE`, and Seedance task through exact dependency edges.
- Targeted redraw retains unaffected panel IDs/hashes and stales the
  dependent grid, prompt, review, Gate and task.
- Full redraw supersedes the complete prior storyboard/panel/grid set and
  its transitive dependents.
- Same-command and same-content storyboard completion replay creates no
  additional artifacts/events and does not change redraw counters.

### Project validation

`ProjectStore.validate()` now reports stable errors for:

- negative, malformed, or reservation-inconsistent redraw counters:
  `REDRAW_COUNTER_INVALID`;
- multiple current grids/prompts/reviews/tasks for one segment:
  `DUPLICATE_CURRENT_ARTIFACT`;
- a current prompt review not bound to the exact current
  source/prompt/grid/character set and hashes:
  `PROMPT_REVIEW_STALE`;
- a Seedance package whose internal manifest is malformed, has a missing or
  extra path, has a member hash mismatch, or has a wrong aggregate hash:
  `ARTIFACT_HASH_MISMATCH`.

Existing approval validation continues to report
`APPROVAL_HASH_MISMATCH` or `APPROVAL_STALE` for a current
`STORYBOARD_GATE` whose reviewed IDs/hashes no longer match current
artifacts.

Redraw expectations are derived from `STORYBOARD_REDRAW_RESERVED` events.
The filesystem is used only to verify registered bytes/manifests. Projection
and `rebuild-status` remain event-only; the complete workflow rebuild test
removes registry projections, rebuilds them from the event chain, and
asserts exact status equality plus successful validation.

### Downstream truthfulness

The public storyboard, review, structured prompt, prompt review, Gate and
lean package services establish the downstream fixture state. The existing
real-media chain remains:

```text
video-import
VIDEO_GATE
roughcut-build
ROUGH_CUT_GATE
capcut-package
final-import
FINAL_GATE
delivery-build
```

The full affected suite confirms that no stage requires an animatic and
that `video-import` still rejects a video without a real audio stream using
`VIDEO_AUDIO_STREAM_MISSING`.

## Changed Files

- `ai_manga_workflow/services/stages.py`
- `ai_manga_workflow/services/seedance.py`
- `ai_manga_workflow/kernel/store.py`
- `tests/test_storyboard_revisions.py`
- `tests/test_delivery_e2e.py`
- `.superpowers/sdd/2026-07-29-seedance-package-workflow-optimization/task-5-report.md`

`ai_manga_workflow/kernel/projections.py`, `tests/helpers.py`,
`tests/test_seedance_prompts.py`, and `tests/test_video_roughcut.py` required
no Task 5 edits because the existing transitive projection, public fixture
construction, structured prompt unit coverage and real-media tests already
expressed the required behavior.

## Self-review

- Event authority: counters are checked against reservation events, not
  inferred files.
- Exact invalidation: dependency edges use artifact IDs first and hashes only
  for legacy unambiguous fallback.
- Character scope: stage input collection filters by the segment's declared
  character asset bindings.
- Atomicity/immutability: no commit, staging, recovery, path-safety or
  transaction behavior was weakened.
- Dry-run: no dry-run write path was added or changed.
- Package safety: the existing canonical Seedance member validation is reused
  before filesystem comparison.
- Downstream provenance: media task checks still require current exact inputs,
  current Gate approval, exact internal manifest and real audio/video probe
  metadata.
- Legacy exclusions: no `ANIMATIC`, audio artifact pipeline, SRT, migration,
  or legacy package behavior was restored.

## Risks and Concerns

- The affected four-file suite is green, including a two-segment complete
  workflow and exact rebuild. A dedicated multi-character/two-segment visual
  replacement integration test would provide additional redundancy, but the
  enforced per-segment character input filter and exact artifact-ID closure
  directly implement that boundary.
- Validation may intentionally report more than one error for a forged event
  stream (for example duplicate current review artifacts plus stale review
  provenance). Error codes are stable; callers should treat the report as a
  set of independent findings.

## Commits

None. Git was not used.

## Fix round 1

### Status

PASS

All five independent review findings were addressed without adding
owner-wide invalidation, directory-derived projection facts, skipped tests,
animatic behavior, external APIs, or legacy compatibility.

### Finding 1: character replacement crossed segment boundaries

Root cause:

- visual completion superseded every current `VISUAL_ASSET` with the same
  owner/type;
- the shared `SEGMENT_PLAN` and initial storyboard artifacts carried the
  visual catalog and broad Gate inputs as transitive artifact dependencies;
- every prompt depended on the shared plan, so one changed character reached
  unrelated segments through the dependency closure.

Fix:

- visual completion resolves current assets by ordered logical `asset_id`;
- identical content plus identical metadata reuses the exact existing
  artifact ID, hash, version and formal file;
- only changed or removed logical assets are superseded;
- unchanged staging duplicates are drained transactionally to an already
  registered current destination with the same hash; the immutable
  destination is never overwritten, and pending recovery can use it;
- the current visual catalog records the complete ordered final asset
  provenance;
- `SEGMENT_PLAN` artifact dependencies contain the script only, while full
  Visual Gate ID/hash provenance is retained in metadata;
- storyboard panels bind only their exact visual hashes/artifact IDs;
  storyboard binds ordered panels plus the segment plan, not the catalog.

RED/mutation evidence:

```text
python -m pytest tests/test_storyboard_revisions.py::test_character_replacement_invalidates_only_referencing_segment -q
ERROR: owner-wide final-asset mutation made the revised VISUAL_GATE catalog
fail one-to-one validation during fixture construction
```

The mutation was removed immediately. GREEN:

```text
python -m pytest tests/test_storyboard_revisions.py::test_character_replacement_invalidates_only_referencing_segment -q
1 passed in 2.79s

python -m pytest tests/test_discussion_and_stages.py::test_visual_revision_reuses_unchanged_logical_asset_exact_identity -q
1 passed in 1.65s
```

The two-segment fixture now uses `hero` for `seg-001`, `sidekick` for
`seg-002`, and shared `street`. Replacing only `hero` preserves the exact
street/sidekick IDs and hashes and every `seg-002`
storyboard/prompt/review/Gate/task artifact, while the `seg-001` dependent
chain becomes stale.

### Finding 2: full Gate evidence was not persisted and Gate stale did not stale task

Root cause:

- `storyboard_gate_artifact_ids` incorrectly contained the lean task inputs;
- task dependency edges intentionally omitted prompt review, so replacing
  only review staled the Gate but not the task;
- approval invalidation projection only handled delivery packages.

Fix:

- `SEEDANCE_TASK` metadata now persists the exact full per-segment Gate
  evidence IDs and positional hashes plus approval ID;
- artifact dependency IDs remain the lean prompt/grid/characters list;
- `APPROVAL_STALE` stales only tasks whose
  `storyboard_gate_approval_id` matches the stale approval;
- media provenance accepts exact per-segment evidence as a subset of an
  episode Gate, verifies its positional hashes against that approval, and
  separately verifies lean inputs.

RED:

```text
python -m pytest tests/test_storyboard_revisions.py::test_prompt_review_replacement_stales_task_bound_to_storyboard_gate -q
FAILED: current SEEDANCE_TASK remained VALIDATED
```

GREEN:

```text
python -m pytest tests/test_storyboard_revisions.py::test_prompt_review_replacement_stales_task_bound_to_storyboard_gate -q
1 passed
```

### Finding 3: dependency ordering and duplicates were hidden by set assertions

Root cause:

- prompt/review dependencies inherited registry insertion order;
- tests compared sets and therefore could not detect positional ID/hash
  mismatch or duplicates.

Fix:

- prompt order is exactly source, storyboard, grid, storyboard-ordered
  panels, segment plan, then relevant characters in
  `segment.character_asset_ids` order;
- review order is source, prompt, grid, then characters in the same logical
  order;
- task order is approved prompt, grid, then approved characters;
- every positional hash list is generated from the same ordered artifact
  list;
- missing, duplicate or ambiguous singletons/panels/characters are rejected.

RED:

```text
python -m pytest tests/test_storyboard_revisions.py::test_seedance_artifacts_bind_only_their_exact_dependency_sets -q
FAILED: artifact ID differed at positional index 1
```

GREEN:

```text
python -m pytest tests/test_storyboard_revisions.py::test_seedance_artifacts_bind_only_their_exact_dependency_sets -q
1 passed
```

The test directly compares complete ID and hash lists; it uses no set or
sort operation for dependency assertions.

### Finding 4: low-level task validator accepted forged structure

Root cause:

The Store validator checked files below a project-contained package root but
did not relate the task owner, segment, episode, version, root, registered
member path, task SHA and prompt manifest member.

Fix:

- task owner must be `segment` and resolve to a registered segment;
- metadata `segment_id` must equal the owner;
- root must be exactly
  `episodes/{episode}/05_seedance_tasks/{segment}/vNN`;
- the task registered path must be the canonical
  `Seedance提示词.txt` member for that version;
- shared `canonical_seedance_destination()` validation is reused;
- task SHA must equal the prompt manifest member;
- all member hashes, aggregate hash and actual paths remain exact.

RED:

```text
python -m pytest tests/test_storyboard_revisions.py::test_validate_rejects_forged_seedance_task_owner -q
FAILED: validate returned no error for owner_type=episode
```

GREEN expanded forged matrix:

```text
python -m pytest tests/test_storyboard_revisions.py::test_validate_rejects_forged_seedance_task_structure -q
7 passed in 16.12s
```

The seven cases cover owner, segment metadata, root, registered path,
version, task SHA and manifest prompt hash.

### Finding 5: prompt review character validation was not episode-aware

Root cause:

The Store validator selected every current visual artifact in the project
whose logical ID matched the segment, regardless of owner episode, project
identity, asset type, or duplicate current logical identity.

Fix:

- episode assets are limited to the segment's episode;
- project assets must belong to the current project ID;
- only character assets resolve character bindings;
- each ordered logical ID must resolve to exactly one current character;
- same-episode duplicates, wrong types, missing characters and extra review
  bindings report `PROMPT_REVIEW_STALE`;
- another episode may use the same logical ID without affecting the review.

RED:

```text
python -m pytest tests/test_storyboard_revisions.py::test_prompt_review_validation_ignores_same_logical_asset_in_other_episode -q
FAILED: unexpected PROMPT_REVIEW_STALE
```

GREEN:

```text
python -m pytest tests/test_storyboard_revisions.py::test_prompt_review_validation_ignores_same_logical_asset_in_other_episode -q
1 passed

python -m pytest tests/test_storyboard_revisions.py::test_prompt_review_validation_rejects_ambiguous_or_wrong_type_character -q
2 passed in 4.31s
```

### Recovery regression and final verification

The first video/delivery regression exposed two staging-cleanliness failures:

```text
test_complete_workflow_is_truthful_and_rebuildable
test_final_import_pending_transaction_is_recoverable_and_not_orphaned
45 passed, 2 failed
```

Both shared the reused-source staging evidence root cause. After the
transactional identical-destination drain fix:

```text
targeted recovery/staging tests: 2 passed in 13.51s
video + delivery: 47 passed in 187.17s
```

Extended required group:

```text
python -m pytest tests/test_storyboard_revisions.py tests/test_seedance_prompts.py tests/test_video_roughcut.py tests/test_delivery_e2e.py tests/test_discussion_and_stages.py tests/test_segments_storyboards_seedance.py tests/test_kernel.py -q
277 passed in 393.32s (0:06:33)
```

Task 5 brief command before the final forged-matrix expansion:

```text
python -m pytest tests/test_storyboard_revisions.py tests/test_seedance_prompts.py tests/test_video_roughcut.py tests/test_delivery_e2e.py -q
82 passed in 242.67s (0:04:02)
```

Fresh final Task 5 brief command after the seven-case forged matrix:

```text
python -m pytest tests/test_storyboard_revisions.py tests/test_seedance_prompts.py tests/test_video_roughcut.py tests/test_delivery_e2e.py -q
88 passed in 257.87s (0:04:17)
```

### Fix round 1 changed files

- `ai_manga_workflow/kernel/projections.py`
- `ai_manga_workflow/kernel/store.py`
- `ai_manga_workflow/services/stages.py`
- `ai_manga_workflow/services/seedance.py`
- `ai_manga_workflow/services/media.py`
- `tests/helpers.py`
- `tests/test_storyboard_revisions.py`
- `tests/test_discussion_and_stages.py`
- `tests/test_video_roughcut.py`
- `.superpowers/sdd/2026-07-29-seedance-package-workflow-optimization/task-5-report.md`

### Fix round 1 self-review

- No dependency assertion uses set/sort to hide order.
- Full approval evidence and lean artifact dependencies are separate.
- Approval invalidation is keyed by exact approval ID, not owner/type.
- Visual supersede is keyed by logical asset identity and exact reuse result.
- Directory traversal is used only to validate registered package bytes; it
  is not a projection or invalidation authority.
- The Store reuses shared canonical Seedance path safety.
- Same-hash reuse does not overwrite an immutable destination.
- Pending transaction validation accepts that drain only when the exact
  destination/hash is already a current registered artifact.
- Dry-run, task-bound media provenance, real audio requirements, path
  confinement, event hash chains, replay and publication-gap recovery remain
  covered.
- No Task 6 documentation/acceptance work was included.

### Fix round 1 commits

None. Git was not used.

## Fix round 2

### Status

PASS

The two remaining Important security/consistency findings were addressed.
No Task 6 work, external integration, owner-wide invalidation, canonical
path relaxation, artifact immutability bypass, or recovery bypass was added.

### Finding 1: the stage character resolver accepted a foreign project owner

Root cause:

- `_ordered_segment_characters()` limited candidates to the `episode` and
  `project` owner types;
- episode-owned candidates were bound to the segment episode, but a
  project-owned candidate was accepted without requiring its `owner_id` to
  equal the current snapshot project's `project_id`.

RED:

```text
python -m pytest tests/test_storyboard_revisions.py::test_character_resolver_rejects_foreign_project_owner tests/test_storyboard_revisions.py::test_character_resolver_accepts_current_project_owner tests/test_kernel.py::test_identical_destination_drain_rechecks_hash_after_intent_fsync -q
F.F
2 failed, 1 passed in 1.31s
```

The foreign-owner test failed with
`Failed: DID NOT RAISE CommandFailure`. The legal current-project character
case already passed.

Fix:

- resolve the current project ID only from `snapshot["project"]`;
- accept a project-owned character only when
  `artifact.owner_id == snapshot.project.project_id`;
- retain episode ownership filtering, character-only filtering, current
  status filtering, ordered logical IDs, and exactly-one-current resolution.

GREEN:

```text
python -m pytest tests/test_storyboard_revisions.py::test_character_resolver_rejects_foreign_project_owner tests/test_storyboard_revisions.py::test_character_resolver_accepts_current_project_owner tests/test_kernel.py::test_identical_destination_drain_rechecks_hash_after_intent_fsync -q
3 passed in 0.33s
```

### Finding 2: identical-destination drain had a commit-time TOCTOU gap

Root cause:

- commit preflight verified that an existing destination had the staged
  source's exact SHA-256;
- after the transaction intent and temporary event log were fsynced, the
  publish loop checked only `destination.is_file()` before deleting the
  staging source;
- a destination changed between preflight and publish could therefore cause
  the staging source to be deleted and command events to be published.

The deterministic RED hook replaced destination bytes immediately after the
intent fsync. The test failed with `Failed: DID NOT RAISE CommandFailure`,
confirming the command committed through the gap.

Fix:

- immediately before draining an identical destination, re-read and compare
  its SHA-256 with the exact expected hash persisted in the transaction
  intent;
- on mismatch, terminate with the existing `CONFLICT` destination-content
  semantics;
- do not publish the temporary event log or delete the staging source;
- retain the pending intent and staging bytes for recovery.

Focused recovery GREEN:

```text
python -m pytest tests/test_kernel.py::test_identical_destination_drain_rechecks_hash_after_intent_fsync tests/test_kernel.py::test_commit_recovers_files_moved_before_event_log_replace tests/test_discussion_and_stages.py::test_visual_revision_reuses_unchanged_logical_asset_exact_identity tests/test_delivery_e2e.py::test_final_import_pending_transaction_is_recoverable_and_not_orphaned -q
4 passed in 8.11s
```

The new test also asserts that the event log is byte-identical after failure,
the command is absent from the event projection, the staging source still
contains the expected bytes, the changed destination is not overwritten,
and the transaction intent remains present.

### Required Task 5 regression

```text
python -m pytest tests/test_storyboard_revisions.py tests/test_seedance_prompts.py tests/test_video_roughcut.py tests/test_delivery_e2e.py -q
........................................................................ [ 80%]
..................                                                       [100%]
90 passed in 258.44s (0:04:18)
```

### Fix round 2 changed files

- `ai_manga_workflow/services/stages.py`
- `ai_manga_workflow/kernel/store.py`
- `tests/test_storyboard_revisions.py`
- `tests/test_kernel.py`
- `.superpowers/sdd/2026-07-29-seedance-package-workflow-optimization/task-5-report.md`

### Fix round 2 self-review

- Project ownership is checked against the snapshot project identity, not
  merely the `project` owner type.
- Episode-aware, character-only, unique-current and ordered character
  resolution remains unchanged.
- Destination canonicalization, protected namespaces, registered
  destination/hash binding, source confinement and immutable-destination
  rules remain unchanged.
- The destination is rehashed against the exact per-file intent hash at the
  final drain boundary.
- A failed final precondition publishes no command or artifact event, leaves
  the destination untouched, and preserves both intent and staging source.
- Existing publication-gap recovery and final-import recovery remain green.
- No production or test behavior was skipped or marked xfail.
- No Task 6 work was included.

### Fix round 2 commits

None. Git was not used and the non-Git workspace was not initialized.
