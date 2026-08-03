# Task 2 Review Package — Non-Git Workspace

Base: filesystem state after approved Task 1. Head: current live filesystem after Task 2.

No Git repository exists. Review only the live files listed here and compare behavior to `task-2-brief.md`; the implementer report is untrusted evidence.

## Hash transitions

- `ai_manga_workflow/kernel/models.py`: `384F6514A0CAB18C186DBE572FC5F8BC01217415C5A9F4646204A7E857BE963A` → `F7F2E41939DABEFFCE3EA3BEBC37BFCE5C035E8DDF2221281ED2EE4AB3E35A4F`
- `ai_manga_workflow/services/segments.py`: `228E667260DAE754D0A1CE1DAB5C0AC48C1CC5EF90F02B0FED1E740F7A2B6CC4` → `22797791DE78C5D413B67A2EFC89199A6B735899F8BC6CA8D2210D1410CBE573`
- `ai_manga_workflow/services/stages.py`: `4FC25B753B0AB2809792F2C73F7361EAA008BC9EAAC8DB0EEAA80054455AE198` → `3F721D768082DF0E2795DC9C8058ED9541EBDA5D2079A5C58CBF78E830956572`
- `tests/helpers.py`: `7E54AEA9D80EE089989C426E1F4FC1E4AA7F2FC479B0880EBB915F86783F8698` → `C4CCC09AC19B04CCEA683A66D84B36513DEF7252B4C2541E34769803A06A8C07`
- `tests/test_segments_storyboards_seedance.py`: `23F96803CBEEF7306C7894F175A5EA67C8509965AD810140E0C910CE60942F03` → `1B2C6191A763882EF3207A1C9CB6F651606853F8F44CC4C5856A5982F8A6F814`
- `tests/test_kernel.py`: `28D57358258CB4D849DF5335D1ED94BCAE60B91B15B83B298B62B52B984AEBDD` → `C26FB3F9532AC04763E26EBF2DC088E6F75F7587ABC08A34395B8DE3D2ACB9C4`

Created:

- `ai_manga_workflow/services/temporal_density.py` — current `79B83DE434DF97EDA18E9CF23D3F54F1CB33B92B0772B01E04B3E6F5DAD5AB6E`
- `tests/test_temporal_density.py` — current `D809DAA991F98AD550A5F051F66191ED876E3C4C84010B68815C7CA41149FE8D`

## Exact review set

- `ai_manga_workflow/services/temporal_density.py`
- `ai_manga_workflow/kernel/models.py` at `SegmentManifest`
- `ai_manga_workflow/services/segments.py` dynamic allocation, validation, registration call site
- `ai_manga_workflow/services/stages.py` segment contracts, target call sites, review-sidecar completion/artifact mapping
- Task-2 changes in `tests/helpers.py`, `tests/test_temporal_density.py`, `tests/test_segments_storyboards_seedance.py`, `tests/test_kernel.py`

## Evidence

- Requirements: `task-2-brief.md`
- Implementer report: `task-2-report.md`
- Reported RED: missing module, then old two-argument signature.
- Reported GREEN: `161 passed in 126.18s` for the three named modules.
- Dedicated invalid-sidecar test: `1 passed`.

Review named invariants concretely: invalid duration must precede total error without TypeError; exact episode target reaches direct/normal/recovery call sites; segment review sidecar cannot register invalid formal output; Task 1 professional packet fields remain intact; no Task 3/4 schema appears.
