# Task 1 Report — Versioned Professional Skill and Hash-Bound Task Packets

STATUS: DONE_WITH_CONCERNS

## Files created

- `skills/seedance-motion-directing/SKILL.md`
- `skills/seedance-motion-directing/agents/openai.yaml`
- `skills/seedance-motion-directing/references/professional-role-prompts.md`
- `skills/seedance-motion-directing/references/dramaturgy-and-visible-action.md`
- `skills/seedance-motion-directing/references/information-density.md`
- `skills/seedance-motion-directing/references/dynamic-storyboard.md`
- `skills/seedance-motion-directing/references/seedance-prompt-grammar.md`
- `skills/seedance-motion-directing/references/audiovisual-causality.md`
- `skills/seedance-motion-directing/references/review-rubric.md`
- `skills/seedance-motion-directing/references/reference-prompt-analysis.md`
- `skills/seedance-motion-directing/references/source-attribution.md`
- `skills/seedance-motion-directing/examples/early-completion.md`
- `skills/seedance-motion-directing/examples/repetitive-motion.md`
- `skills/seedance-motion-directing/examples/intentional-hold.md`
- `skills/seedance-motion-directing/examples/good-bad-pairs.md`
- `ai_manga_workflow/services/professional_skills.py`
- `tests/test_professional_skill_packets.py`

## Files modified

- `agent.md`
- `ai_manga_workflow/services/stages.py`
- `ai_manga_workflow/kernel/store.py` — minimal storage exception/binding for immutable `task_packets/<run>/skill/...` snapshots, which are task-packet inputs rather than versioned artifacts.
- `tests/test_segments_storyboards_seedance.py`

## RED evidence

Command:

```powershell
pytest tests/test_professional_skill_packets.py -q
```

Observed before production edits: `7 failed, 1 passed in 5.01s`. The focused failures were expected: `ModuleNotFoundError: No module named 'ai_manga_workflow.services.professional_skills'`, absent `skill_inputs` and professional fields in packets, and missing `skills/seedance-motion-directing/SKILL.md`.

## GREEN evidence

Focused GREEN command:

```powershell
pytest tests/test_professional_skill_packets.py -q
```

Output: `8 passed in 12.12s`.

Required focused-regression command:

```powershell
pytest tests/test_professional_skill_packets.py tests/test_segments_storyboards_seedance.py -q
```

Final output: `66 passed in 77.79s (0:01:17)`.

## Skill validation

Command:

```powershell
$env:PYTHONUTF8='1'; python C:\Users\qwert147\.codex\skills\.system\skill-creator\scripts\quick_validate.py skills\seedance-motion-directing
```

Output:

```text
Skill is valid!
```

`agents/openai.yaml` was regenerated deterministically from the final Skill with `generate_openai_yaml.py`; `PYTHONUTF8=1` was needed because that system utility otherwise reads UTF-8 Chinese Skill content using the Windows GBK default.

## TDD requirement self-review

1. Each professional stage has the specified exact identity and version `1.0.0`: covered by parametrized packet test.
2. `skill_inputs` is non-empty and keys match `skill_input_hashes`: covered for every professional stage.
3. Every snapshot is project-relative, exists, and SHA-256 matches: covered for every copied file.
4. Principles, decision rules, forbidden behaviors, and output contract are non-empty: covered for packet and persisted run record.
5. Mutating one copied snapshot blocks completion through existing locked-input hash verification: covered by `test_mutated_professional_skill_snapshot_blocks_stage_completion`.
6. Non-professional writer packet/run has none of the new fields: covered.
7. Preparation replay returns the original packet with unchanged professional fields and hashes: covered.
8. Skill frontmatter, required directory structure, one-level routing links, and four source-attribution categories: covered by deterministic repository test; the system validator separately passed.

The implementation rejects unsupported professional stages with `ValueError`, derives the source root only from `Path(__file__).resolve().parents[2] / skills / seedance-motion-directing`, adds no artifact IDs for Skill files, and only routes stage-selected snapshots.

## Non-Git checkpoint

This workspace is intentionally not a Git repository. No Git initialization, commit, or commit claim was made: skipped.

## Concerns and scope exclusions

- This task agent was explicitly prohibited from delegating, so no fresh subagent forward evaluation was run. Deterministic repository tests encode the forward-test cases; the controller is responsible for the independent GREEN evaluator requested by the brief.
- No Task 2–5 work was added: no temporal linter, dynamic segmentation implementation, dynamic storyboard behavior, or prompt-review workflow redesign.
- No external generation/editing/TTS/publishing/browser/API integration was introduced. `acceptance_runs/phibee-nuonu-chengdu-v2` was not modified.

## Fix round 1 — Important findings from review round 0

STATUS: DONE

### Files modified in this fix round

- `ai_manga_workflow/services/stages.py`
- `tests/test_professional_skill_packets.py`
- `skills/seedance-motion-directing/examples/repetitive-motion.md`
- `skills/seedance-motion-directing/examples/intentional-hold.md`
- `.superpowers/sdd/2026-08-01-seedance-temporal-density-and-agent-skill/task-1-report.md`

### RED evidence

The first focused RED exposed a fixture-location error in the new pending test as well as the expected example failure:

```powershell
pytest tests/test_professional_skill_packets.py::test_professional_pending_preparation_recovers_packet_and_skill_snapshots tests/test_professional_skill_packets.py::test_motion_skill_examples_keep_passing_prose_inside_approved_facts -q
```

Output: `2 failed in 5.93s`. The pending test selected the first pre-existing fixture packet and failed with `KeyError: 'skill_inputs'`; the example test failed because `Approved passing input (after a hash-bound user decision)` was absent. The test was corrected, before production edits, to derive the exact run ID from this command's pending intent.

The corrected RED command was the same command. Output: `2 failed in 2.77s`. The targeted pending recovery failure was:

```text
UnboundLocalError: cannot access local variable 'run' where it is not associated with a value
ai_manga_workflow/services/stages.py:683
```

The semantic forward case still failed because the examples lacked a hash-bound approved passing input.

### Minimal fixes

- `_recover_pending_preparation()` now validates the intent collection shape, then assigns and validates `draft`, `payload`, and `run` (including run ID, stage, and scope) before reading `run.skill_inputs` to validate the file count and destinations.
- The repetitive-motion and intentional-hold examples now separate original approved input from 2–3 unapplied candidates, explicitly wait for a hash-bound choice, and provide a post-decision approved input whose facts match the passing natural prose.
- The deterministic semantic test requires the candidate count, waiting instruction, named candidate fact, post-decision approved input, and fact parity between that input and passing prose.

### GREEN evidence

Focused amended-code command:

```powershell
pytest tests/test_professional_skill_packets.py::test_professional_pending_preparation_recovers_packet_and_skill_snapshots tests/test_professional_skill_packets.py::test_motion_skill_examples_keep_passing_prose_inside_approved_facts -q
```

Output: `2 passed in 2.08s`.

Task 1 focused regression:

```powershell
pytest tests/test_professional_skill_packets.py -q
```

Output: `10 passed in 16.48s`.

Task 1 required combined regression:

```powershell
pytest tests/test_professional_skill_packets.py tests/test_segments_storyboards_seedance.py -q
```

Output: `68 passed in 99.42s (0:01:39)`.

### Skill validation

Command:

```powershell
$env:PYTHONUTF8='1'; python C:\Users\qwert147\.codex\skills\.system\skill-creator\scripts\quick_validate.py skills\seedance-motion-directing
```

Output:

```text
Skill is valid!
```

### Fix-round self-review and concerns

- Pending professional-stage recovery now verifies byte-identical restoration of the original task packet and every recorded Skill snapshot, plus exactly one committed event for the interrupted command.
- The semantic forward case prevents a candidate obstacle/reaction from appearing in passing prose unless it is also present in the explicitly post-decision approved input.
- No Minor finding remains separate: the strengthened semantic test covers the deferred overlap.
- Scope stayed within the two Important findings. No external API, Task 2–5 behavior, acceptance-run content, or unrelated refactor was added.
- This workspace remains intentionally non-Git. No repository initialization, commit, or commit claim was made.
- No subagent forward evaluation was performed because this task and fix-round brief explicitly prohibited delegation; deterministic tests provide the required forward case for this round.

## Fix round 2 — Approved-fact action parity

STATUS: DONE

### Files modified in this fix round

- `tests/test_professional_skill_packets.py`
- `skills/seedance-motion-directing/examples/repetitive-motion.md`
- `.superpowers/sdd/2026-08-01-seedance-temporal-density-and-agent-skill/task-1-report.md`

### RED evidence

The semantic parity test was first amended to require the complete visible action fact `other clears the wet edge`, rather than merely checking the noun phrase `wet edge`.

Command:

```powershell
pytest tests/test_professional_skill_packets.py::test_motion_skill_examples_keep_passing_prose_inside_approved_facts -q
```

Output: `1 failed in 1.00s`. The `all(...)` parity assertion failed because the passing prose contained `other clears the wet edge` while the post-decision approved input did not.

### Minimal fix

The post-decision approved input in `examples/repetitive-motion.md` now explicitly states that one character slips a step behind while the other clears the wet edge. No other Skill example or production behavior changed.

### GREEN evidence

Focused semantic test:

```powershell
pytest tests/test_professional_skill_packets.py::test_motion_skill_examples_keep_passing_prose_inside_approved_facts -q
```

Output: `1 passed in 0.04s`.

Task 1 focused regression:

```powershell
pytest tests/test_professional_skill_packets.py -q
```

Output: `10 passed in 16.90s`.

### Skill validation

Command:

```powershell
$env:PYTHONUTF8='1'; python C:\Users\qwert147\.codex\skills\.system\skill-creator\scripts\quick_validate.py skills\seedance-motion-directing
```

Output:

```text
Skill is valid!
```

### Concerns and scope

- All visible action facts in the repetitive-motion passing prose are now present in the explicitly post-decision approved input, including which character clears the wet edge.
- Scope was limited to the one open review finding. No delegation or Git initialization occurred.
- No remaining concern was identified within fix round 2 scope.
