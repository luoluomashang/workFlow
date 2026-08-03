# Task 3 Review Package — Non-Git Workspace

Base: approved Task 2 live filesystem. Head: current Task 3 filesystem. No Git exists; review only listed live files.

## Hash transitions

- `services/temporal_density.py`: `4738510BE1E12B4B7D26D557B2B56F6D96C576AB4FC6A4303627A0FD77E4052F` → `F8C226F8F07F9C540D8A687233B50FE80E2C64A391E06AED974BC4465A26B0AA`
- `services/storyboards.py`: `901E529639121D23E2FA40635BBB6A5601AFBA8558DEBA7D6DDE1CDAAE3DD608` → `EA7222B9F02851229741C2D20084A9235992B0EC0C8626644EA219730ED04461`
- `services/stages.py`: `E7C920820302C27D681E6100F1A7FED87C9B579B6C6E0E3660970142227331DC` → `1D361FFB7F10866BFA6837081AC4AB10FDF823D6EB0D532B15C62361800E3A50`
- `services/professional_skills.py`: `035B3A8BB0933B7D86DE869C0344DE716B6C32A09E5E45051ADD20A6AFCD7D1C` → `0C702211427CC0574E9F453E50DCCD46B30CE28875757C83A3A357BA0C31AEAB`
- `tests/helpers.py`: `C4CCC09AC19B04CCEA683A66D84B36513DEF7252B4C2541E34769803A06A8C07` → `B0499383547220EE4DE70689932225C53B5FB8D35D5DF3E7CE0E88505D6F5C56`
- `tests/test_segments_storyboards_seedance.py`: `A2C3A47A230A7AF30BA8CE463A940F92F7CD5C255135D9ABF4BFC1C2DE70F51D` → `007894EBE6046C1BD0A7CAD538D7237D38663608FADB362FB6EC9B1E3A21672E`

Created:

- `tests/test_storyboard_temporal_plans.py`: `0A0B8EFF5B4B7169448AD6CA95AB1A0A69CE3393EB260CC82036EAF51715E65F`
- `skills/seedance-motion-directing/scripts/lint_temporal_plan.py`: `DD8370B165E33E20B51E5E52D72BCD9386A9071552AC619181691187984EDDEB`

Unplanned but reported modification:

- `ai_manga_workflow/services/seedance.py`: current `BC22C537CEB0F1579F15583D2574F4DD2BFCECF7A69D2A601B3D741006A51C0A`; pre-task hash was not captured. The implementer says it adds existing `STORYBOARD_REVIEW` to package core inputs. Review whether this is required and does not alter the final bundle boundary.

`tests/test_professional_skill_packets.py` hash remained unchanged; professional snapshot behavior was exercised without editing that test.

## Exact review set

- All files above, limited to Task 3-related logic/fixtures.
- Requirements: `task-3-brief.md`.
- Evidence: `task-3-report.md`.

## Reported verification

- Initial RED: missing `measure_temporal_plan` import.
- Recovery semantic RED: invalid JSON proceeded to source-hash conflict.
- Focused temporal/recovery GREEN: `8 passed`.
- Combined four modules: `111 passed in 87.78s`.
- CLI 0/1/2 exit paths, compileall, and Skill route existence reported passing.

Review specifically: wrong-type safety; interval coverage including hold; result phase panel-relative; tail exception cannot mask invalid hold; original-s01 yields all three intended risks; review normal/recovery invalid sidecar cannot register/replay; CLI does not duplicate rules and runs from its Skill path; the extra `seedance.py` change does not put review JSON/MD into the final task bundle.
