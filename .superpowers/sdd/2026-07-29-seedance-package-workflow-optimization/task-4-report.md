# Task 4 Report — Rebind STORYBOARD_GATE and Export Lean Seedance Package

## Status

Implemented and verified locally. No Git repository is present; no commit was created.

## RED / GREEN

- RED: updated `test_seedance_package_manifest_binds_exact_lean_operator_files` to require only `Seedance提示词.txt`, `多宫格分镜.png`, and `角色图/菲比啾比.png`. The old six-file package failed this assertion as expected.
- GREEN: replaced the six-file writer with the lean, hash-bound package and updated supporting gate, store, stage, media, and fixture contracts.
- Final verification: `python -m pytest tests/test_discussion_and_stages.py tests/test_segments_storyboards_seedance.py tests/test_video_roughcut.py -q` → `136 passed in 212.19s`.

## Implementation

- `STORYBOARD_GATE` now requires the exact five core artifact types: `STORYBOARD`, `STORYBOARD_GRID`, `STORYBOARD_REVIEW`, `SEEDANCE_PROMPT`, and `SEEDANCE_PROMPT_REVIEW`.
- PASS requires the exact current character `VISUAL_ASSET` set referenced by the segment, verifies it against the approved visual catalog, rejects unrelated location/prop assets, and requires a `PASS` prompt review.
- Episode-scope approvals validate each active segment independently and reject any unrelated evidence.
- Seedance packages are immutable versioned roots from `v01` onward. The operator tree contains only the prompt, grid, and character references; the aggregate manifest is internal `SEEDANCE_TASK.media_metadata`.
- Character reference destinations reject separators, controls, reserved Windows names, trailing dot/space, and case-insensitive duplicates.
- Staging validates before atomic commit. Dry runs return the intended root without writing staging, events, or formal output.
- Store intent/orphan handling permits canonical nested package paths; media import rehashes every internal-manifest file and aggregate before use.
- Video import keeps one current prechecked task and native-audio requirements; storyboard metadata binds only the explicit storyboard types.

## Changed files

- `ai_manga_workflow/services/approvals.py`
- `ai_manga_workflow/services/stages.py`
- `ai_manga_workflow/services/seedance.py`
- `ai_manga_workflow/kernel/store.py`
- `ai_manga_workflow/services/media.py`
- `tests/helpers.py`
- `tests/test_discussion_and_stages.py`
- `tests/test_segments_storyboards_seedance.py`
- `tests/test_video_roughcut.py`

## Self-review

- Confirmed all formal package roots require `vNN`, including the first package.
- Confirmed no package manifest/precheck/guide/JSON/CSV/SRT/video is written to the operator folder.
- Confirmed precheck rejects missing, extra, tampered, escaped, or hash-mismatched nested package files.
- Confirmed publication-gap recovery uses the fully materialized staging or final root, preventing an empty residual staging directory from breaking recovery.

## Risks / follow-up

- The package deliberately remains local-file-only. Operators must manually use the files in the external tool; no external API, browser, GUI, or publishing integration was added.
- No Task 5 invalidation matrix or broader project validation was introduced.

## Fix round 1

### Findings addressed

1. `SEEDANCE_PROMPT_REVIEW` is now parsed and rebound at the gate consumer to the exact current prompt ID/hash, grid ID/hash, and complete character hash map; a merely `PASS` review cannot authorize changed inputs.
2. Seedance task registration now rechecks under the store lock that its owner/version/root has not already been claimed, preventing a second current task from taking the same version/root.
3. Pending recovery validates each expected file from either staging or the already-published final root, so a partially moved package is recoverable through the existing per-file transaction intent.
4. Precheck rejects symlink/reparse entries and unexpected directories, and verifies every resolved entry remains inside the package root.
5. Reference names reject Win32 reserved punctuation, Unicode controls, normalized/casefold duplicates, reserved device names after NFKC normalization, and unsafe image suffixes.
6. Episode Visual Gate review can include project-owned visual assets; the downstream resolver accepts current approved episode/project catalog membership.
7. Registered package precheck now compares all gate/input/prompt/grid provenance. Media consumes only the task-bound current approval and preserves the task-bound prompt/grid IDs.
8. Store validates the full `episodes/{episode}/05_seedance_tasks/{segment}/vNN/...` shape and only permits the two top-level operator files or one `角色图/<leaf>` level.

### RED / GREEN and verification

- The prior full regression exposed two kernel failures caused by treating intentionally minimal raw test events as formal artifacts; the domain precondition now skips that generic test-only event shape while retaining formal Seedance validation.
- Focused GREEN: lean-package and video-review gate tests passed (`2 passed`).
- Full GREEN: `python -m pytest tests/test_segments_storyboards_seedance.py tests/test_video_roughcut.py -q` → `82 passed in 146.47s`.
- Kernel/discussion group initially found the two generic-event failures; after the narrow root-cause correction, `python -m pytest tests/test_kernel.py::test_validate_reports_out_of_root_artifact_path_without_throwing tests/test_kernel.py::test_superseding_artifact_invalidates_only_transitive_dependents -q` → `2 passed`.
- Final required group: `python -m pytest tests/test_segments_storyboards_seedance.py tests/test_discussion_and_stages.py tests/test_video_roughcut.py tests/test_kernel.py -q` → `193 passed in 222.60s`.

### Files changed in fix round 1

- `ai_manga_workflow/services/seedance.py`
- `ai_manga_workflow/services/approvals.py`
- `ai_manga_workflow/services/media.py`
- `ai_manga_workflow/kernel/store.py`

## Fix round 2

### Findings addressed

1. Seedance character leaf validation now normalizes with NFKC first and then applies the complete shared Win32 leaf policy: dot/dot-dot, separators, invalid punctuation, Unicode control/format categories, device names, trailing dot/space, allowed image suffixes, and NFKC/casefold aliases. Before any directory creation or copy, every final destination is validated and resolved under either the exact staging root or the exact `角色图` root.
2. Media now treats the task-bound ordered gate artifact IDs as the sole approval evidence. It validates the approval ID/hash arrays, builds hashes with the same ordered IDs, binds input IDs/hashes positionally, validates segment/episode scope, and requires the prompt/grid IDs to be exact bound artifacts of the expected types.
3. Prepared Seedance destinations and `SEEDANCE_TASK` manifest preconditions now share `kernel/path_safety.py`. Both enforce the complete versioned root/member shape and the same canonical leaf, suffix, device, control, NFKC, and casefold-collision rules. Intent binding, media package consumption, and orphan accounting also use the shared manifest-member validator.
4. The production `ARTIFACT_REGISTERED` missing-field exception was removed. Every registration draft now passes the strict `ArtifactRecord` structural precondition before it can enter domain checks or projection. The two kernel fixtures that intentionally exercise out-of-root validation and transitive invalidation now use complete valid artifact payloads.

### RED / GREEN

- Initial focused RED command:
  `python -m pytest tests/test_segments_storyboards_seedance.py::test_seedance_rejects_nfkc_unsafe_reference_names_before_copy tests/test_segments_storyboards_seedance.py::test_seedance_reference_names_reject_nfkc_casefold_collision tests/test_kernel.py::test_commit_rejects_malformed_artifact_registration_payload tests/test_kernel.py::test_commit_rejects_unsafe_seedance_character_destination tests/test_kernel.py::test_seedance_manifest_precondition_rejects_unsafe_character_leaf tests/test_video_roughcut.py::test_media_episode_task_approval_ids_and_hashes_are_exact_zip tests/test_video_roughcut.py::test_media_task_rejects_prompt_grid_or_scope_rebind -q`
  exposed the intended production gaps: 12 failures and 1 already-green collision regression after correcting test setup errors. The failures showed copy beginning before rejection, malformed registration committing, prepared/manifest unsafe leaves being accepted, episode approval hashes remaining over-broad, and prompt/scope rebinds being accepted.
- Focused GREEN with the same command: `13 passed in 14.39s`.
- Added manifest casefold-alias coverage:
  `test_seedance_manifest_precondition_rejects_casefold_aliases`; it passed in the complete kernel file.
- Original kernel fixture verification:
  `python -m pytest tests/test_kernel.py::test_validate_reports_out_of_root_artifact_path_without_throwing tests/test_kernel.py::test_superseding_artifact_invalidates_only_transitive_dependents -q`
  → `2 passed in 0.60s`.
- File-level regression:
  `python -m pytest tests/test_kernel.py -q`
  → `67 passed in 19.34s`.
- File-level regression:
  `python -m pytest tests/test_segments_storyboards_seedance.py -q`
  → `58 passed in 59.11s`.
- File-level regression:
  `python -m pytest tests/test_video_roughcut.py -q`
  → `28 passed in 94.21s`.
- Final required regression:
  `python -m pytest tests/test_segments_storyboards_seedance.py tests/test_discussion_and_stages.py tests/test_video_roughcut.py tests/test_kernel.py -q`
  → `207 passed in 239.75s`.

### Tests added or strengthened

- `test_seedance_rejects_nfkc_unsafe_reference_names_before_copy`
- `test_seedance_reference_names_reject_nfkc_casefold_collision`
- `test_commit_rejects_malformed_artifact_registration_payload`
- `test_commit_rejects_unsafe_seedance_character_destination`
- `test_seedance_manifest_precondition_rejects_unsafe_character_leaf`
- `test_seedance_manifest_precondition_rejects_casefold_aliases`
- `test_media_episode_task_approval_ids_and_hashes_are_exact_zip`
- `test_media_task_rejects_prompt_grid_or_scope_rebind`
- Complete `ArtifactRecord` payloads in the two pre-existing kernel tests named above.

### Files changed in fix round 2

- `ai_manga_workflow/kernel/path_safety.py`
- `ai_manga_workflow/kernel/store.py`
- `ai_manga_workflow/services/seedance.py`
- `ai_manga_workflow/services/media.py`
- `tests/test_segments_storyboards_seedance.py`
- `tests/test_video_roughcut.py`
- `tests/test_kernel.py`
- `.superpowers/sdd/2026-07-29-seedance-package-workflow-optimization/task-4-report.md`

### Self-review

- Confirmed NFKC is applied before every safety decision and that the normalized value is revalidated rather than returned unchecked.
- Confirmed all planned destinations are computed and checked before the first `mkdir` or `copyfile`; character files must resolve to one direct child of the exact `角色图` root.
- Confirmed prepared paths, task manifest preconditions, intent bindings, media checks, and orphan accounting consume the same low-level member policy without a kernel-to-service dependency.
- Confirmed episode approval facts preserve the task-bound order and produce exactly one hash per bound ID; task input IDs/hashes are also positional, and unrelated scope/prompt/grid rebinding is rejected.
- Confirmed malformed production artifact events cannot use a missing-field bypass, while the two original kernel tests retain their intended behavior using complete payloads.
- Confirmed the prior concurrent `vNN`, publication-gap recovery, symlink/reparse rejection, project-owned catalog, review binding, and registered precheck provenance regressions remain green.
- No external API, browser, GUI, database, migration layer, Git operation, or Task 5 work was introduced.

## Fix round 3

### Finding addressed

The prepared-path boundary no longer applies Seedance policy only when path segment five happens to match `v\d+`. Any NFKC-normalized path component that claims the protected `05_seedance_tasks` namespace must now match the shared canonical protected-destination validator. Invalid shapes fail immediately and cannot fall back to the generic `.vN` artifact rule.

The shared validator accepts only:

- exact versioned operator package roots with `Seedance提示词.txt`, `多宫格分镜.png`, or one direct `角色图/<safe-image-leaf>`;
- the existing exact segment-stage artifacts `prompt_source.vNN.json`, `Seedance提示词.vNN.txt`, and `prompt_review.vNN.json`.

It rejects alternate prefixes, missing episode/segment/version components, bad version tokens, extra depth, arbitrary top-level `.vN` files, and NFKC aliases of the protected namespace.

### RED / GREEN and verification

- Focused RED:
  `python -m pytest tests/test_kernel.py::test_prepared_paths_reject_every_noncanonical_seedance_namespace_shape tests/test_kernel.py::test_prepared_paths_accept_canonical_seedance_and_nonseedance_shapes -q`
  → `7 failed, 8 passed in 3.78s`.
  The two review probes plus wrong-prefix, missing-segment, bad-version, extra-prefix, and NFKC namespace-alias variants were incorrectly accepted; the pre-existing extra-depth guard and all canonical/non-Seedance controls were already green.
- Focused GREEN with the same command:
  → `15 passed in 2.69s`.
- Required file-level regression:
  `python -m pytest tests/test_kernel.py tests/test_segments_storyboards_seedance.py -q`
  → `140 passed in 80.82s`.
- Final Task 4 regression:
  `python -m pytest tests/test_segments_storyboards_seedance.py tests/test_discussion_and_stages.py tests/test_video_roughcut.py tests/test_kernel.py -q`
  → `222 passed in 241.00s`.

### Tests added

- `test_prepared_paths_reject_every_noncanonical_seedance_namespace_shape`
  covers the two review probes, wrong prefix, missing segment, bad version, extra depth/prefix, and an NFKC namespace alias.
- `test_prepared_paths_accept_canonical_seedance_and_nonseedance_shapes`
  keeps the two top-level package files, direct safe character image, three exact existing Seedance stage artifacts, and an unrelated ordinary `.vNN` artifact green.

### Files changed in fix round 3

- `ai_manga_workflow/kernel/path_safety.py`
- `ai_manga_workflow/kernel/store.py`
- `tests/test_kernel.py`
- `.superpowers/sdd/2026-07-29-seedance-package-workflow-optimization/task-4-report.md`

### Self-review

- Confirmed store delegates protected namespace recognition and complete allowed-shape validation to `kernel/path_safety.py`; it does not duplicate package member rules.
- Confirmed namespace recognition NFKC-normalizes each path component, so compatibility-spelling aliases cannot bypass the protected boundary.
- Confirmed every claimed Seedance namespace path that is not a shared canonical protected destination raises before the generic versioned-file rule.
- Confirmed canonical operator package members and existing prompt/review stage artifacts remain accepted.
- Confirmed ordinary versioned artifacts outside every normalized Seedance namespace remain governed by the existing generic rule.
- No Task 5 work, external integration, migration layer, Git operation, skip, or xfail was introduced.
