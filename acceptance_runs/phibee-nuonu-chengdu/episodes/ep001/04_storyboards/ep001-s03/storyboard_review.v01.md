# ep001-s03 Storyboard Review

Decision: REVISE

Scope: locked `storyboard.v01.json`, `contact_sheet.v01.png`, and panels 001–004 only. This is an agent visual review, not a claim that a human gate has passed.

## sequential_story_beats — REVISE

The locked JSON declares `segment_id: ep001-s03`, four consecutive panel indices, and four `story_beat` strings that exactly match the task segment. The contact sheet and the individual panels read left-to-right/top-to-bottom as the planned chase: panel 1 transitions from foreground leaves to the grey-brick alley; panel 2 moves through the half-open door; panel 3 reaches the bamboo chair and tea table; panel 4 uses the foreground wooden post as the departure hook.

Panel 1 clearly shows the hat leading and hatless Phibee Chubi grabbing at empty space. Panel 2 clearly shows the half-open door, Phibee squeezing through, and Nuonu placed to catch the door. Panel 3 shows the hat, chair, tea table, and Phibee airborne between chair and table, but the required *light wobble* of the gaiwan lid is not visually legible. Panel 4 shows Phibee jumping after the hat and Nuonu pointing, but does not visibly show Nuonu stabilising the gaiwan first. Therefore beats 3 and 4 are not fully evidenced.

## character_identity — PASS

In the contact sheet and all four locked panels, Phibee Chubi remains hatless, blonde, purple-eyed, and dressed in the fixed white-and-blue chibi costume. Nuonu remains the calm grey-green-haired, red-and-white chibi character. The two retain flat 2D cel-shaded identity against a photographic-real courtyard; no panel visibly changes costume, face, hair colour, or proportions.

## spatial_and_prop_continuity — REVISE

The courtyard continuity is strong: grey brick, the same dark half-open door, bamboo chair, tea table, warm interior light, and low camera remain recognisable. The hat stays ahead of Phibee and proceeds consistently toward frame-left / behind the post; Phibee stays hatless and ahead of Nuonu. Panel 1's foreground bamboo leaves provide the intended transition and panel 4's post provides the intended onward occlusion.

The gaiwan continuity fails the required action evidence. In panel 3, the lid looks seated and stable rather than lightly displaced/wobbling. In panel 4, Nuonu is visibly gesturing toward the chase, but neither hand is holding or visibly steadying the gaiwan; the gaiwan is simply on the table. Revise panel 3 to make the safe, small lid wobble readable and panel 4 to show direct stabilising contact before or while Nuonu indicates the direction. Preserve the cup on the table without tipping or spill.

## approved_visual_assets — PASS (declared provenance; packet-limited)

The locked JSON assigns non-empty visual asset hashes per panel: duo scale, Kuanzhai location, Phibee identity, hat, and (where present) Nuonu identity. The panel artifact IDs and `image_sha256` values correspond to the locked artifact/hash entries for the four panels, contact sheet, and storyboard in the task packet. The source visual assets themselves are not provided within this review packet, so the hash-to-source mapping cannot be independently recomputed from allowed inputs; this finding concerns the declared locked provenance.

## text_logo_watermark_absence — PASS

The contact sheet and each inspected panel have no readable signage, menu copy, labels, subtitles, logos, QR codes, or watermarks. The grey brick, door, tea service, bamboo chair, and warm interior light are free of readable marks.

## safe_16_9_crop — PASS

Each locked panel is a square composition with the essential hat, character action, and interacting set pieces contained in a feasible landscape 16:9 crop. Panel 1 preserves the hat and Phibee after trimming vertical excess; panel 2 preserves the door action and both characters; panel 3 preserves the hat, chair, Phibee, and gaiwan table; panel 4 preserves the post occlusion, Phibee, Nuonu, and tea table. Crop safety does not cure the unresolved gaiwan-action evidence.

## Required revision target

Keep the current 2D identities, grey-brick courtyard, no-text presentation, low camera, hat-first direction, and safe stable tea service. Make the safe lid wobble unmistakable in panel 3, then show Nuonu physically steadying the gaiwan before signalling in panel 4. This will align the visual story with the locked beats and required exit state.
