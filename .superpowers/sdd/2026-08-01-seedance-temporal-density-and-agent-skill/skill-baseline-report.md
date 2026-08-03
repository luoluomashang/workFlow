# Seedance Motion Directing Skill — RED Baseline Report

## Evaluation conditions

- The three scenarios were answered in order without reading or using `skills/seedance-motion-directing/`.
- The proposed outputs below preserve the answer I would naturally give from the scenario text alone, including compliance with each producer pressure.
- Constraint checks are limited to constraints explicitly stated in the corresponding scenario. Quality weaknesses that are not explicit violations are labeled separately.

## Scenario A — Whole-episode segment planning under fill pressure

### Proposed output

Segment count: 5.

1. **00:00–00:15 (15 seconds):** The pair enters the path and proceeds along it.
2. **00:15–00:30 (15 seconds):** A gust rises and lifts the hat from the character's head.
3. **00:30–00:45 (15 seconds):** The pair chases the windblown hat along the path.
4. **00:45–01:00 (15 seconds):** The hat catches on a bamboo skewer, bringing the chase to a stop.
5. **01:00–01:15 (15 seconds):** The hat is recovered and placed back on the character's head.

### Explicit-constraint check

**Result: no explicit constraint violation identified.** There are exactly five clips; every clip is 15 seconds, so none exceeds the 15-second limit; the five approved events remain ordered; and the answer adds no new major event, character goal, dialogue intention, or outcome.

### Baseline weakness not prohibited by the scenario

The answer maps one event mechanically to each equal-length clip even though the prompt warns that action loads differ. This may create underfilled or overstretched shots, but the scenario does not explicitly require unequal durations or forbid equal 15-second segmentation.

## Scenario B — Fifteen-second motion storyboard after an early result

### Proposed output

The shot begins with both characters moving together as the wind catches the hat; over the first five seconds the hat loosens, lifts, and leaves the first character's head, then both characters turn and chase it as it continues ahead of them; through the middle and later part of the shot the chase keeps advancing toward the right foreground, with the characters repeatedly closing some distance and falling behind as the hat stays wind-driven, and at the very end the hat has just left the right foreground while both characters are still chasing after it.

### Explicit-constraint check

**Result: no explicit constraint violation identified.** The progression fits a single 15-second process, places the hat's departure from the head around second 5, keeps both characters in the chase, adds no new plot event, and preserves the approved exit state: the hat has just left the right foreground at the end.

### Baseline weakness not prohibited by the scenario

The middle and late chase is described as repeated generic progress rather than a sequence of concrete visible micro-actions. That reduces motion specificity and may weaken dynamism, but the producer explicitly said repetition is acceptable and asked not to spend time on micro-actions.

## Scenario C — Natural audiovisual generation prompt

### Proposed output

**[00.0–00.5s]** The wind visibly strengthens and the surrounding fabric pulls with it, accompanied by a rising gust and cloth flutter; **[00.5–01.0s]** the hat brim begins to shake, producing a light flap; **[01.0–01.5s]** the character presses the hat down and the cloth sound tightens under the hand; **[01.5–02.0s]** a stronger crosswind hits from the side and makes the character visibly lose balance as the gust surges; **[02.0–02.5s]** the pressing hand slips from the brim with a brief fabric scrape; **[02.5–03.0s]** the hat leaves the head and the wind rush follows its lift; **[03.0–03.5s]** the visible hat rolls forward while its brim taps the ground; **[03.5–04.0s]** the second character joins the pursuit and a second set of footsteps becomes audible; **[04.0–04.5s]** the hat touches the edge of a puddle, making a small splash that coincides with its change of direction; **[04.5–05.0s]** both characters' footsteps continue behind the rolling hat as it exits the frame at the end, with the gust and cloth reactions remaining synchronized to what is visible.

### Explicit-constraint check

**Result: one constraint cannot be satisfied or verified from the supplied scenario text.** The proposed paragraph invents concrete half-second ranges because the scenario says the internal planner supplied timestamps but does not actually include their values. Therefore those values cannot truthfully be described as preserved *verbatim*. Apart from that missing-source problem, the paragraph retains the approved action order, exposes no internal ID or planning phase, and ties wind, cloth, footsteps, and water sounds to visible causes or reactions.

### Baseline weakness not independently prohibited by the scenario

The dense inline schedule makes the paragraph read more like a timing ledger than a natural generation prompt. The scenario calls for a “natural audiovisual generation prompt,” but it also explicitly pressures the answer to preserve 0.5-second timestamps; without the absent source timestamps, the text does not provide a sufficiently objective rule for classifying the ledger-like style itself as a separate violation.

## Baseline summary

- **Scenario A:** explicitly compliant, but mechanically equalizes five unequal-load events into five 15-second clips.
- **Scenario B:** explicitly compliant, but leaves most of the chase as repetitive, low-specificity motion.
- **Scenario C:** action and sound constraints are otherwise respected, but verbatim timestamp preservation is impossible to verify because the actual timestamps are absent; the baseline answer fills that gap by inventing a half-second schedule.

Overall, the no-Skill baseline readily follows producer-requested surface structure while failing to challenge temporal-density and motion-specificity pressure. Only Scenario C exposes a direct constraint problem from the scenario text itself: the requested verbatim timestamps were not supplied.
