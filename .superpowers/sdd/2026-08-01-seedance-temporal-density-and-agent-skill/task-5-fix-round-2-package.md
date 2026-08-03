# Task 5 Fix Round 2 Package — Non-Git Workspace

Finding: `task-5-review-round-1.md`.

Report: `task-5-report.md`, section `Review round 2 — exact storyboard schema and recovery validation`.

Changed live files:

- `ai_manga_workflow/services/storyboards.py`: `CF3ED2120039843726077BB5E06E6BD63AD19A18E866DB53763EE1CBB454E29C`
- `ai_manga_workflow/services/stages.py`: `1BFDAED2208D1804BE65B0B052D9CCDB9078B1A0DBB2044B8923C7C813B50BCB` → `CABA902CF3D2F39FE722A4AFCCB4B55DD2695F7E1988C2D686F448A7C24162B6`
- `tests/test_seedance_revision_decisions.py`: `525D9301BEB4A4538ECA112DA8C3FB151CDCE12FB792E6A4AEF66F3BCE69D3B5` → `85DD2311275ACE020529CDABF0A25A4DC34DC8F814CD01C4A8E069A54F0F7039`
- `tests/test_segments_storyboards_seedance.py`: `FE2161D9FF2A9203E14EC3D06654571F535AD29BBB77B2B06F148EB909B95494` → `0AA94E4209D163E18FB6CBCEC536D8F875297A29A2C24ADC1EA226B0D506E4F9`
- `tests/test_storyboard_temporal_plans.py`: `9519D075B8759CFA7C50EE85454652976046EEE30357385C36A4F1AB00535ECC`

Evidence:

- Exact validator/normal/pending RED: 5 failed → GREEN 5.
- Full-redraw authorization/semantic/image-binding matrix: 7 passed.
- Directly affected four-file partitions: 163 passed.
- Delivery file after first full resource error: 19 passed.
- Full attempt 1: 479 passed, 4 roughcut setup errors.
- Full attempt 2: 475 passed, 8 video-roughcut failures; captured FFmpeg/x264 `malloc of size 11744448 failed`, with ~1.8 GB free virtual memory. No postproduction workaround or product weakening was added.
- Previous round's full suite before this scoped change: 471 passed.
- v2/v3 hashes and gate state unchanged.

Re-review only the remaining Critical: exact source/registered root and panel schemas, normal and pending recovery validation, generic full complete-document semantic identity, unknown-field rejection for all revision kinds, and allowed image binding changes. Treat the captured FFmpeg virtual-memory failure as verification evidence to assess, not as permission to inspect unrelated postproduction code. Workflow gate/import ordering remains separate.

Integrity correction: `tests/test_storyboard_temporal_plans.py` is a retained
Task 5 covering file, including the machine-readable `progress_state_fields`
contract assertion and the round-2 fixture compatibility update. The earlier
package captured its pre-final-write hash. The controller re-read the live file
and recorded the final hash above; no production file or test content was
changed as part of this bookkeeping correction.
