# Storyboard Review — ep001-s04 (re-review)

decision=REVISE

Scope: locked `segments.v01.json`, `storyboard.v02.json`, deterministic `storyboard_grid.v02.png`, and all three locked panel PNGs. This is a storyboard-director preflight only; it does **not** constitute the human `STORYBOARD_GATE` decision.

## Input integrity

All six locked inputs match their task-packet SHA-256 values. The deterministic grid is 4992×936, assembled from three 1664×936 native 16:9 panels.

## Re-review finding

The prior defect is fixed: in the redrawn panel 2, 糯糯 is behind 菲比啾比, both of 糯糯’s hands are clear of the skewer, and her physical intervention first occurs in panel 3. However, the redraw now removes the approved panel-2 action itself: 菲比啾比’s hands are visibly open above/behind the skewer and do not grip it, while the locked segment beat still requires “双手拖住远大于自身的串串竹签向安全锅边移动”. The revised storyboard JSON also explicitly says “未触碰”, contradicting its own unchanged `story_beat`. This is not ready for generation because the action instruction and required beat conflict.

## Required checks

| Check | Result | Evidence |
|---|---|---|
| `sequential_story_beats` | REVISE | Panel 1 correctly moves from the s03 hat trajectory to the canopy and scent distraction. Panel 3 correctly begins 糯糯’s intervention by stabilizing the skewer and catching the hat. Panel 2 now keeps 糯糯 observing, but does not depict 菲比啾比 gripping or dragging the skewer, so the approved 50–55 s beat is absent. |
| `character_identity` | PASS | 菲比啾比 remains the blonde, purple-eyed character in the white/black/blue outfit; 糯糯 remains the pale green-haired character in red. Their faces, costumes, palettes, and no-hat states are consistent in all panels. |
| `spatial_and_prop_continuity` | REVISE | The single hat stays on the blank canopy in panels 1–2 and transfers to 糯糯’s hand in panel 3. The pot and furniture remain stable and separate from the skewer. 糯糯’s intervention timing is now correct, but panel 2 leaves the skewer untouched on the ground, which does not lead into panel 3’s “稳住竹签” action as specified by the approved beat. |
| `approved_visual_assets` | PASS | Each panel declares the same approved hashes for 菲比啾比, 糯糯, the sole hat, and chuanchuan location. Locked image artifact IDs and SHA-256 values agree between the task packet and storyboard JSON. |
| `text_logo_watermark_absence` | PASS | The grid and every panel contain no subtitles, titles, readable environmental text, logos, or watermarks. The canopy is blank. |
| `safe_16_9_crop` | PASS | All panels are exact 16:9 at 1664×936. The hat, both characters, pot, and relevant skewer action remain within safe framing with clear separation from the hot pot. |

## Required revision

Revise only panel 2 and its locked JSON action/position/continuity fields: keep 糯糯 behind/left observing with both hands clear of the skewer; place both of 菲比啾比’s black-gloved hands in unmistakable contact around the skewer and show her actively dragging it toward the safe area near—but clearly separated from—the stable pot. Preserve the sole hat on the blank canopy, character identities, and current 16:9 framing. This restores the approved panel-2 beat while keeping 糯糯’s first intervention exclusively in panel 3.

After the panel, storyboard JSON, and deterministic grid are updated together, rerun specialist review before requesting the separate human gate.
