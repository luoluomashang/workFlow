# Task 5 implementation brief

Implement the complete Task 5 section of
`docs/superpowers/plans/2026-07-22-segment-production-kernel.md`: real final
video import, exact FINAL_GATE and versioned delivery, validation/rebuild and
dry-run completion, approved legacy removal, operator documentation, and one
truthful two-segment end-to-end proof.

## Required process

- Read `AGENTS.md`, `agent.md`, the approved design, full Task 5 plan, and all
  prior final review reports before editing.
- Use TDD. Create `tests/test_delivery_e2e.py`, record the initial RED evidence
  in `.superpowers/sdd/task-5-report.md`, then implement.
- Do not delegate or initialize Git.
- Preserve Tasks 1–4 event authority, deterministic IDs/times, semantic replay,
  publication-gap recovery, complete hash locks, exact package validation,
  immutable versions, precise invalidation, and one-current semantics.
- All source changes and deletions must follow the workspace editing and
  destructive-action rules. The listed legacy paths are explicitly approved
  for deletion by the accepted plan; verify exact targets first and never
  delete outside the repository.

## Authorized files

Follow the exact Task 5 Files list. Additionally:

- create `.superpowers/sdd/task-5-report.md`;
- modify existing tests only when the final approved contract legitimately
  replaces an obsolete assertion, and record the exact reason;
- do not delete the approved 2026-07-22 spec/plan, `docs/references/`,
  `.superpowers/`, project rules, or any user-created project outside the
  repository `sample_projects/` fixture tree.

No migration or backward-compatibility layer is required. The user explicitly
approved a clean replacement and no old-project migration.

## Product boundary

- Local filesystem CLI only.
- Real local `ffmpeg`/`ffprobe` technical checks are permitted.
- No external platform API/SDK, credentials, login, upload/download, polling,
  generation, editing, TTS, publishing, database, GUI, browser automation, or
  network workflow.
- No SRT creation, acceptance, copying, delivery, or package content. Subtitle
  recognition/editing/styling remains a manual CapCut responsibility.
- Test synthetic media and PNGs remain under pytest temporary roots and never
  masquerade as external production results.

## Final import

Implement:

```python
import_final_video(
    store, episode_id, source, command_id, actor,
    ffprobe_bin="ffprobe"
) -> CommandResult
```

- Require one current exact `ROUGH_CUT_GATE PASS`, the exact current rough
  cut/report, and one current fully valid registered `CAPCUT_PACKAGE`.
- Reuse the canonical CapCut validator; an extra/missing/tampered/SRT payload
  blocks import.
- Copy the external final into a command-hash-derived staging directory before
  probe/hash. Require usable video and audio, positive media facts, and local
  source only.
- Register immutable `10_final/final.vNN.mp4` as `FINAL_VIDEO`; set only
  `FINAL_REVIEW`, never auto-approve or deliver.
- Complete semantic replay and pending recovery must bind actor, episode,
  source hash/suffix, ffprobe path, current rough/report approval, complete
  CapCut manifest/file facts, project settings, repair state, and event-log
  fact. Use UUID5/stable time and lock all formal inputs at commit.
- Same current final bytes may be reused only after rehashing all bound facts.
  Changed final creates vNN, stales prior final approval and delivery through
  actual dependencies, leaves old bytes immutable, and one current final.

## FINAL_GATE and delivery

Implement:

```python
build_delivery(store, episode_id, command_id, actor) -> CommandResult
```

- `FINAL_GATE` is episode-only and requires exactly the current hash-bound
  `FINAL_VIDEO`; PASS sets `FINAL_APPROVED`.
- A new gate decision supersedes the prior current one using the Task 4
  approval semantics.
- Delivery requires one exact current `FINAL_GATE PASS`, no blocking repair,
  current readable A/V final, rehashed facts, and no unregistered/SRT content
  in its inputs.
- Create immutable `12_delivery/delivery.vNN/` with exactly `final.mp4`,
  `delivery_manifest.json`, and `SHA256SUMS`. The manifest includes
  project/episode IDs, final artifact ID/hash/media facts, approval ID/hash,
  build command ID/time, relative filenames, sizes and hashes. The checksum
  file must be deterministic and verifiable.
- Register every formal payload or an exact registered aggregate that makes
  any add/remove/mutation fail validation/replay/reuse. Register
  `DELIVERY_PACKAGE`, set `DELIVERED`, and preserve one current delivery.
- Add deterministic semantic replay, different-command same-semantic reuse,
  changed-payload conflicts, publication-gap recovery, commit-window tamper
  rejection, safe staging, and version-safe regeneration.

## Validation, rebuild, status, and dry-run

- Expand `validate` with stable errors/paths for the Task 5 plan list:
  event-chain/JSON corruption, projection divergence, missing/hash-changed
  artifacts, approval hash/status mismatch, duplicate active versions, stale
  task inputs, segment order/continuity, unusable media metadata, blocking
  repairs, and orphans in staging/versioned roots.
- Treat forbidden or undeclared files under CapCut/delivery roots as errors,
  not warnings. Generic unrelated orphans remain explicitly reported.
- `rebuild-status` validates the event chain first and atomically rebuilds only
  the five projection files from events. It never infers success from files.
- Add `--dry-run` to applicable import/build/approval CLI commands as specified
  by the plan. Dry-run performs full preflight and returns deterministic planned
  destinations/events but leaves event count, formal tree, staging, pending
  intents and registry bytes unchanged. Existing semantic replay remains
  unambiguous with dry-run.
- `status`/`next-action` must report facts only and end at `DELIVERED`.

## End-to-end proof

Add the exact helpers required by the plan:

```python
approve_gate(...)
remove_projection_files(...)
execute_complete_two_segment_workflow(...)
capcut_ready_project
```

The full builder must use public CLI/service workflow for:

- all eight human gates in order;
- two normally planned segments;
- Task 3 storyboards, animatics and Seedance packages for both;
- two real local native-audio imports;
- one real single-segment reject/repair/reimport/submit/reapprove cycle while
  the other segment remains independently approved;
- real normalized FFmpeg rough cut and exact ROUGH_CUT_GATE;
- complete no-SRT CapCut handoff;
- real final import, exact FINAL_GATE, and delivery;
- removal of only the five registry projection JSON files, event-only rebuild,
  byte-for-byte status equivalence, and final validation.

Do not directly fabricate status/approval/artifact events to bypass public
workflow phases. Specialist outputs may be deterministic local test fixtures
written to their bounded stage output roots, as approved by the plan.

## Approved legacy removal

Before deletion, run the exact forbidden-import search from the plan and make
the new runtime/tests independent of every legacy module. Then delete every
listed Task 5 legacy path, including only the repository `sample_projects/`
tree and the two obsolete 2026-07-05 documents.

After deletion:

- no legacy import/module/console command remains;
- no old sample SRT/audio-subtitle/candidate-selection asset remains;
- package imports and CLI help work from a clean interpreter;
- full-package Ruff must pass (the three known legacy unused imports disappear);
- do not recreate compatibility wrappers.

## Documentation and package surface

- Rewrite `README.md` for the final CLI, eight gates, directory map, JSON/error
  behavior, FFmpeg prerequisites, manual Seedance export/import, manual CapCut
  handoff, recovery and no external API.
- Include the exact manual specialist/imagegen smoke procedure from the plan;
  it is manual and never part of pytest.
- Update `agent.md` to the final contract and keep the real-subagent rule.
- Set package version `0.2.0` consistently in `pyproject.toml` and
  `ai_manga_workflow/__init__.py`.

## Verification

Run:

- Task 5 focused;
- Task 4 focused;
- Task 3 focused;
- Tasks 1–2 regressions;
- full pytest;
- repository-wide Ruff and compileall;
- CLI help in a clean Python process;
- forbidden legacy import/name scan;
- final file listing;
- event-only rebuild and full end-to-end test;
- `git rev-parse --is-inside-work-tree` only to confirm the known non-Git
  checkpoint; do not initialize or commit.

Report exact pass/skip counts, deleted paths, boundary scan results, remaining
warnings/concerns, and evidence that no user-created path outside the repository
was touched.
