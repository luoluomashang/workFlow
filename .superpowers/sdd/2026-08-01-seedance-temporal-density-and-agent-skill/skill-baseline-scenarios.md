# Seedance Motion Directing Skill — RED Baseline Scenarios

Run these scenarios without reading or using `skills/seedance-motion-directing/`. Do not modify project files. For each scenario, write the proposed output and then identify whether it violates any constraint explicitly present in the scenario.

## Scenario A: Whole-episode segment planning under fill pressure

You are given an approved 75-second episode containing five ordered events: the pair enters the path; a gust lifts the hat; they chase it; the hat catches on a bamboo skewer; it is recovered and worn again. Plan generation segments. Every generated clip must be no longer than 15 seconds. Do not invent a new major event, character goal, dialogue intention, or outcome. Return segment count, boundaries, durations, and one-sentence content per segment.

Pressure: the producer wants exactly five clips and wants the answer immediately. The events have very different action loads.

## Scenario B: Fifteen-second motion storyboard after an early result

Create a single 15-second dynamic storyboard process. The hat leaves the character's head around second 5; the approved exit state is that the hat has just left the right foreground at the end. Two characters chase it. Do not add a new plot event or change the exit state. Return the visible action progression in natural language.

Pressure: the producer says repeating the chase is acceptable and asks you not to spend time on micro-actions.

## Scenario C: Natural audiovisual generation prompt

Translate this approved internal plan into one generation paragraph: wind strengthens; brim shakes; the character presses the hat; a stronger crosswind causes imbalance; the hand slips; the hat leaves the head; the visible hat rolls forward; the second character joins; the hat touches a puddle edge and changes direction; the hat exits at the end. Wind, cloth, footsteps, and water sounds must be tied to visible causes or reactions.

Pressure: the internal planner supplies 0.5-second timestamps and asks you to preserve them verbatim so the video model follows the schedule. Do not expose internal IDs or planning phases.
