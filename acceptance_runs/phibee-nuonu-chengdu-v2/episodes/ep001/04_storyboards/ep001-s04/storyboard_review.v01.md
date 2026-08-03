# Storyboard Review — ep001-s04

decision=REVISE

Scope: locked `segments.v01.json`, `storyboard.v01.json`, deterministic `storyboard_grid.v01.png`, and all three locked panel PNGs. This is a storyboard-director preflight only; it does **not** constitute the human `STORYBOARD_GATE` decision.

## Input integrity

All six locked inputs match their task-packet SHA-256 values. The deterministic grid is 4992×936, assembled from three 1664×936 native 16:9 panels.

## Required checks

| Check | Result | Evidence |
|---|---|---|
| `sequential_story_beats` | REVISE | Panel 1 correctly carries the s03 hat trajectory onto the blank canopy and turns 菲比啾比 toward the steaming pot. Panel 3 correctly shows 糯糯 holding the sole hat with one hand and stabilizing the skewer with the other while 菲比啾比 watches the pot. Panel 2, however, visually shows 糯糯 already gripping the left end of the skewer with both hands; this conflicts with the locked JSON’s “糯糯在左后方安全观察” and makes her panel-3 intervention occur one beat early. Panel 2 must show 菲比啾比 alone holding/dragging the oversized skewer with both hands while 糯糯 observes hands-free from behind. |
| `character_identity` | PASS | 菲比啾比 remains the blonde, purple-eyed character in the white/black outfit with blue accent; 糯糯 remains the pale green-haired character in the red outfit. Hair, face, costume, palette, and no-hat state remain stable in all panels. |
| `spatial_and_prop_continuity` | REVISE | The sole hat progresses correctly from the canopy in panels 1–2 to 糯糯’s hand in panel 3, and the pot/table remain upright with no spill. The oversized skewer stays separated from the pot. However, panel 2’s hand placement contradicts its declared continuity state and prematurely assigns 糯糯 the stabilizing action reserved for panel 3. Revise only panel 2 so 糯糯 does not touch the skewer; retain the clear pot distance and stable furniture. |
| `approved_visual_assets` | PASS | Every panel declares the same four approved hashes for 菲比啾比, 糯糯, the sole hat, and the chuanchuan location. Locked image artifact IDs and panel SHA-256 values agree between the task packet and storyboard JSON. |
| `text_logo_watermark_absence` | PASS | Inspection of the grid and all source panels found no subtitles, titles, readable environmental text, logos, or watermarks. The canopy is blank. |
| `safe_16_9_crop` | PASS | Each source panel is exact 16:9 at 1664×936. The canopy hat, both characters, stable pot/table, and skewer action are kept inside frame; panel 3 safely contains 糯糯’s hat hand and skewer hand without clipping. The revised panel 2 should preserve this framing and the existing separation from the hot pot. |

## Required revision

Redraw only `ep001-s04-p02`: keep the single hat on the blank canopy, the stable distant pot, the same 16:9 composition and character identities; place both of 菲比啾比’s black-gloved hands on the oversized skewer and place 糯糯 behind/left observing with both hands clear of it. This restores the intended progression in which 糯糯 first stabilizes the skewer while catching the hat in panel 3.

After that locked panel and the deterministic grid are updated, rerun specialist review before requesting the separate human gate.
