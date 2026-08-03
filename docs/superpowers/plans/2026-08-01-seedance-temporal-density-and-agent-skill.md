# Seedance Temporal Density and Professional Agent Skill Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local-only, dynamically timed Seedance planning pipeline that catches underwritten segments, repetitive motion, early results, and tail dead zones before generation, while binding each specialist task to a versioned professional Skill and leaving all story-changing fixes to the user.

**Architecture:** Add one repository-local professional Skill whose immutable snapshots are copied into each relevant task packet, one deterministic temporal-density service shared by segment, storyboard, and prompt validators, and schema-v3 contracts that carry information-point identity internally but compile only natural audiovisual prose. Keep the existing event store, `DECISION` artifacts, eight gates, and downstream invalidation model as the sole state system; use the current v2 acceptance project only as a read-only regression fixture and create v3 after the engine passes its tests.

**Tech Stack:** Python 3.11+, standard library dataclasses/JSON/hash/path APIs, existing `ai_manga_workflow` event-backed services and CLI, pytest, local Markdown/JSON/PNG artifacts; no external generation, editing, TTS, publishing, or browser APIs.

## Global Constraints

- Read and follow `agent.md` before every implementation task.
- The repository remains a local file-based AI manga workbench; do not integrate any real external generation, editing, TTS, publishing, login, upload, download, polling, billing, or GUI automation API.
- `seedance_allowed_durations_seconds` remains the project truth source; v3 declares every integer from `4.0` through `15.0`, and every segment remains at most 15 seconds.
- Segment count is dynamic; segment durations are integer seconds and must sum exactly to the approved episode target duration.
- Panel counts remain exactly one of `1, 2, 3, 4, 6, 9`, and `len(story_beats) == panel_count`.
- Internal temporal planning uses 0.5-second increments; the final prompt may retain outer shot ranges but must not contain intra-shot second-by-second directions, temporal IDs, result phases, or planning terminology.
- Seedance uses native audiovisual generation; no separate audio pipeline, SRT, `@图片` numbered reference, visible text, logo, or watermark may be introduced.
- Keep the existing eight gates. Route failures through `SCRIPT_GATE`, `SEGMENT_GATE`, or `STORYBOARD_GATE`; do not add `RHYTHM_GATE`.
- The system may present 2–3 candidate micro-actions or information points but must never apply one automatically. A user-selected option must be recorded as a hash-bound `DECISION` artifact before revision.
- The final Seedance task bundle remains limited to `Seedance提示词.txt`, `多宫格分镜.png`, and `角色图/`.
- Do not add a compatibility layer for old segment, storyboard, prompt-source, review, or task-packet schemas.
- Preserve `acceptance_runs/phibee-nuonu-chengdu-v2` unchanged and usable; create `acceptance_runs/phibee-nuonu-chengdu-v3` only in Task 5.
- This workspace is currently not a Git worktree. Each task retains a commit checkpoint for execution in a worktree; when `git rev-parse --is-inside-work-tree` fails here, record the skip instead of initializing Git or fabricating a commit.

## File Responsibility Map

| File or directory | Responsibility |
|---|---|
| `skills/seedance-motion-directing/` | Versioned professional knowledge, stage routing, examples, attribution, and deterministic lint CLI |
| `ai_manga_workflow/services/professional_skills.py` | Resolve stage profile, snapshot Skill inputs into a task packet, and expose hashes/identity/rules |
| `ai_manga_workflow/services/temporal_density.py` | Shared deterministic duration, dialogue, information-point, result-phase, and tail-dead-zone checks |
| `ai_manga_workflow/kernel/models.py` | Persist the segment rhythm plan in `SegmentManifest` |
| `ai_manga_workflow/services/segments.py` | Validate dynamic segment count, allowed integer duration, rhythm budgets, and exact episode total |
| `ai_manga_workflow/services/storyboards.py` | Validate panel-relative temporal plans and their full segment timeline |
| `ai_manga_workflow/services/seedance_prompts.py` | Validate information-point bindings, compile schema v3 without internal timing, and validate review evidence |
| `ai_manga_workflow/services/stages.py` | Publish stage contracts, bind Skill/decision snapshots, validate review sidecars, and route upstream owners |
| `ai_manga_workflow/services/storyboard_revisions.py` | Require and lock the user decision that authorizes a suggested storyboard revision |
| `ai_manga_workflow/kernel/projections.py` and approval tests | Preserve correct downstream staleness and gate bindings after revisions |

---

### Task 1: Versioned Professional Skill and Hash-Bound Task Packets

**Files:**
- Create: `skills/seedance-motion-directing/SKILL.md`
- Create: `skills/seedance-motion-directing/references/professional-role-prompts.md`
- Create: `skills/seedance-motion-directing/references/dramaturgy-and-visible-action.md`
- Create: `skills/seedance-motion-directing/references/information-density.md`
- Create: `skills/seedance-motion-directing/references/dynamic-storyboard.md`
- Create: `skills/seedance-motion-directing/references/seedance-prompt-grammar.md`
- Create: `skills/seedance-motion-directing/references/audiovisual-causality.md`
- Create: `skills/seedance-motion-directing/references/review-rubric.md`
- Create: `skills/seedance-motion-directing/references/reference-prompt-analysis.md`
- Create: `skills/seedance-motion-directing/references/source-attribution.md`
- Create: `skills/seedance-motion-directing/examples/early-completion.md`
- Create: `skills/seedance-motion-directing/examples/repetitive-motion.md`
- Create: `skills/seedance-motion-directing/examples/intentional-hold.md`
- Create: `skills/seedance-motion-directing/examples/good-bad-pairs.md`
- Create: `ai_manga_workflow/services/professional_skills.py`
- Modify: `ai_manga_workflow/services/stages.py:248-258,735-958`
- Modify: `agent.md`
- Test: `tests/test_professional_skill_packets.py`
- Test: `tests/test_segments_storyboards_seedance.py:385-590`

**Interfaces:**
- Consumes: `file_sha256(path: Path) -> str`, `PreparedFile`, `ProjectStore.root`, and the existing `prepare_stage(store, stage, scope_type, scope_id, command_id, actor) -> CommandResult`.
- Produces: `MOTION_SKILL_VERSION: str`, `PROFESSIONAL_STAGES: frozenset[str]`, `ProfessionalSkillBundle`, and `build_professional_skill_bundle(stage: str, run_id: str, repository_root: Path, staging_root: Path) -> ProfessionalSkillBundle`.
- `ProfessionalSkillBundle` fields are exactly `professional_identity: str`, `skill_version: str`, `professional_principles: tuple[str, ...]`, `decision_rules: tuple[str, ...]`, `forbidden_behaviors: tuple[str, ...]`, `skill_inputs: tuple[str, ...]`, `skill_input_hashes: dict[str, str]`, and `prepared_files: tuple[PreparedFile, ...]`.

- [ ] **Step 1: Write failing tests for the four stage identities and immutable Skill snapshots**

```python
def test_relevant_task_packets_bind_versioned_professional_skill(approved_segment_project):
    fixture = approved_segment_project
    expectations = {
        "segment_plan": "短篇叙事节奏导演兼剪辑师",
        "storyboard": "动态分镜导演兼动作编排师",
        "seedance_prompt": "Seedance视听提示词导演",
        "seedance_review": "独立成片节奏审查导演兼生成可行性审查员",
    }
    for index, (stage, identity) in enumerate(expectations.items(), 1):
        scope_type = "episode" if stage == "segment_plan" else "segment"
        scope_id = "ep001" if scope_type == "episode" else "seg-001"
        prepared = prepare_stage(
            ProjectStore(fixture.root), stage, scope_type, scope_id,
            f"skill-packet-{index}", "test",
        )
        packet = json.loads(
            (fixture.root / prepared.data["task_packet_path"]).read_text(encoding="utf-8")
        )
        assert packet["professional_identity"] == identity
        assert packet["skill_version"] == "1.0.0"
        assert packet["skill_inputs"]
        assert set(packet["skill_inputs"]) == set(packet["skill_input_hashes"])
        for relative in packet["skill_inputs"]:
            assert file_sha256(fixture.root / relative) == packet["skill_input_hashes"][relative]
        assert packet["professional_principles"]
        assert packet["decision_rules"]
        assert packet["forbidden_behaviors"]
        assert packet["output_contract"]


def test_changed_skill_snapshot_blocks_completion(approved_segment_project):
    prepared = prepare_stage(
        ProjectStore(approved_segment_project.root), "storyboard", "segment", "seg-001",
        "skill-hash-change", "test",
    )
    packet_path = approved_segment_project.root / prepared.data["task_packet_path"]
    packet = json.loads(packet_path.read_text(encoding="utf-8"))
    skill_path = approved_segment_project.root / packet["skill_inputs"][0]
    skill_path.write_text(skill_path.read_text(encoding="utf-8") + "\nchanged\n", encoding="utf-8")
    with pytest.raises(CommandFailure, match="locked input"):
        complete_stage(
            ProjectStore(approved_segment_project.root), prepared.data["run_id"],
            approved_segment_project.root / packet["allowed_output_root"],
            "skill-hash-change-complete", "test",
        )
```

- [ ] **Step 2: Run the focused tests and confirm the packet fields are absent**

Run: `pytest tests/test_professional_skill_packets.py -q`

Expected: FAIL because `professional_skills.py` and the new task-packet fields do not exist.

- [ ] **Step 3: Create the thin Skill entry, routed references, examples, and attribution**

Use `superpowers:writing-skills` for this step. Set the front matter and routing contract exactly as follows, then put the approved rules from the design spec into the named references rather than duplicating them in `SKILL.md`:

```markdown
---
name: seedance-motion-directing
description: Plan and review dynamically timed Seedance segments, temporal storyboards, natural audiovisual prompt prose, and pacing evidence without adding unapproved story content.
version: 1.0.0
---

# Seedance Motion Directing

Read `references/professional-role-prompts.md` for the current stage identity.
For segment planning also read `dramaturgy-and-visible-action.md` and `information-density.md`.
For storyboard work also read `dynamic-storyboard.md` and `audiovisual-causality.md`.
For prompt work also read `seedance-prompt-grammar.md` and `audiovisual-causality.md`.
For review work also read `review-rubric.md`, all four examples, and the stage-specific references above.
Never add an event, goal, result, or dialogue intention that is absent from approved inputs.
Never put intra-shot timing language or internal information-point identifiers into the final Seedance prompt.
When a story-changing fix is needed, return 2–3 candidates and wait for a hash-bound user decision.
```

The references must encode the approved 0.5-second grid, duration budgets, result-phase bands, repeated-motion definition, audiovisual causality rule, nine-part professional prompt structure, the local prompt-document analysis, and source classification. Each example must contain an input temporal plan, expected issue codes, 2–3 suggestions where failing, and the expected compiled prose where passing.

- [ ] **Step 4: Implement professional bundle creation and task-packet snapshotting**

```python
MOTION_SKILL_VERSION = "1.0.0"
PROFESSIONAL_STAGES = frozenset({
    "segment_plan", "storyboard", "seedance_prompt", "seedance_review",
})

@dataclass(frozen=True, slots=True)
class ProfessionalSkillBundle:
    professional_identity: str
    skill_version: str
    professional_principles: tuple[str, ...]
    decision_rules: tuple[str, ...]
    forbidden_behaviors: tuple[str, ...]
    skill_inputs: tuple[str, ...]
    skill_input_hashes: dict[str, str]
    prepared_files: tuple[PreparedFile, ...]

def build_professional_skill_bundle(
    stage: str,
    run_id: str,
    repository_root: Path,
    staging_root: Path,
) -> ProfessionalSkillBundle:
    if stage not in PROFESSIONAL_STAGES:
        raise ValueError(f"unsupported professional stage: {stage}")
    source_root = repository_root / "skills" / "seedance-motion-directing"
    names = _STAGE_FILES[stage]
    relative_paths: list[str] = []
    hashes: dict[str, str] = {}
    files: list[PreparedFile] = []
    for name in names:
        source = source_root / name
        destination = f"task_packets/{run_id}/skill/{name}"
        staged = staging_root / run_id / "skill" / name
        staged.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, staged)
        relative_paths.append(destination)
        hashes[destination] = file_sha256(staged)
        files.append(PreparedFile(staged, destination))
    profile = _PROFILES[stage]
    return ProfessionalSkillBundle(
        profile["identity"], MOTION_SKILL_VERSION,
        tuple(profile["principles"]), tuple(profile["decision_rules"]),
        tuple(profile["forbidden_behaviors"]), tuple(relative_paths), hashes,
        tuple(files),
    )
```

In `prepare_stage`, call the builder only for `PROFESSIONAL_STAGES`, merge `skill_input_hashes` into `locked_input_hashes`, add all seven professional fields to both the packet and run record, and include `bundle.prepared_files` in the same atomic `store.commit` as `task.json`. Derive `repository_root` from `Path(__file__).resolve().parents[2]`; do not search arbitrary parent directories.

- [ ] **Step 5: Update `agent.md` and run task-packet regression tests**

Add rules requiring the four exact identities, the repository Skill snapshot, the nine-part instruction structure, and the prohibition on automatic story additions. Then run:

`pytest tests/test_professional_skill_packets.py tests/test_segments_storyboards_seedance.py -q`

Expected: PASS, including hash mutation rejection and no changes to unrelated stage packets.

- [ ] **Step 6: Run the Skill content audit and checkpoint the task**

Run: `rg -n "version: 1.0.0|短篇叙事节奏导演|动态分镜导演|Seedance视听提示词导演|独立成片节奏审查" skills/seedance-motion-directing ai_manga_workflow/services/professional_skills.py`

Expected: all four identities and version appear in authoritative files.

Run: `git rev-parse --is-inside-work-tree`

If it returns `true`, run:

```bash
git add agent.md skills/seedance-motion-directing ai_manga_workflow/services/professional_skills.py ai_manga_workflow/services/stages.py tests/test_professional_skill_packets.py tests/test_segments_storyboards_seedance.py
git commit -m "feat: bind professional Seedance skill to task packets"
```

If it reports that the directory is not a repository, record `Task 1 commit skipped: workspace is not a Git worktree`; do not initialize Git.

---

### Task 2: Episode-Level Dynamic Segment and Rhythm Planning

**Files:**
- Create: `ai_manga_workflow/services/temporal_density.py`
- Modify: `ai_manga_workflow/kernel/models.py:125-158`
- Modify: `ai_manga_workflow/services/segments.py:44-181,268-410`
- Modify: `ai_manga_workflow/services/stages.py:16-62,918-944,1370-1420,2600-2640`
- Modify: `tests/helpers.py:96-135`
- Test: `tests/test_temporal_density.py`
- Test: `tests/test_segments_storyboards_seedance.py:44-130,385-435`

**Interfaces:**
- Consumes: `ProfessionalSkillBundle` from Task 1 and `EpisodeManifest.target_duration_seconds`.
- Produces: `estimate_dialogue_seconds(text: str, delivery: str) -> float`, `validate_rhythm_plan(rhythm_plan: Any, duration_seconds: float, panel_count: int, path: str) -> tuple[ValidationIssue, ...]`, `validate_episode_duration_allocation(segments: list[dict[str, Any]], episode_target_duration_seconds: float, allowed_durations: set[float]) -> tuple[ValidationIssue, ...]`, and `validate_segment_plan(data: dict, project: dict, episode_target_duration_seconds: float) -> tuple[SegmentManifest, ...]`.
- `SegmentManifest` gains `rhythm_plan: tuple[dict[str, Any], ...]` immediately after `story_beats`.

- [ ] **Step 1: Write failing tests for variable count, exact episode total, integer durations, dialogue estimates, and rhythm rows**

```python
def test_dynamic_segment_plan_accepts_mixed_durations_that_sum_to_episode_target():
    data = episode_plan([9, 12, 15, 15, 12, 12])
    manifests = validate_segment_plan(
        data,
        {"seedance_allowed_durations_seconds": list(range(4, 16)),
         "approved_visual_assets": {"hero", "street"}},
        75.0,
    )
    assert [item.target_duration_seconds for item in manifests] == [9, 12, 15, 15, 12, 12]
    assert len(manifests) == 6


@pytest.mark.parametrize("durations", ([15, 15, 15, 15], [15, 15, 15, 15, 15, 4]))
def test_dynamic_segment_plan_rejects_episode_total_mismatch(durations):
    with pytest.raises(CommandFailure) as error:
        validate_segment_plan(episode_plan(durations), project_config(), 75.0)
    assert error.value.code == "DURATION_ALLOCATION_INVALID"


@pytest.mark.parametrize("duration", [3, 4.5, 16])
def test_dynamic_segment_plan_rejects_out_of_range_or_fractional_duration(duration):
    with pytest.raises(CommandFailure) as error:
        validate_segment_plan(episode_plan([duration, 15, 15, 15, 15, 11]), project_config(), 75.0)
    assert error.value.code == "INVALID_SEGMENT_DURATION"


def test_dialogue_estimator_uses_delivery_and_punctuation():
    assert estimate_dialogue_seconds("等等！", "neutral") == 1.0
    assert estimate_dialogue_seconds("等等！", "slow") == pytest.approx(1.25)
    assert estimate_dialogue_seconds("等等！", "fast") == pytest.approx(1.0)
```

The `episode_plan` fixture must create one `rhythm_plan` row per story beat with the exact fields `duration_seconds`, `narrative_function`, `required_information_points`, `result_target_phase`, and `intentional_hold`; its per-segment rhythm durations must sum to that segment duration.

- [ ] **Step 2: Run the focused tests and confirm the old validator accepts invalid totals or lacks the new signature**

Run: `pytest tests/test_temporal_density.py tests/test_segments_storyboards_seedance.py -q`

Expected: FAIL on missing module/signature/`rhythm_plan` contract.

- [ ] **Step 3: Implement shared deterministic duration primitives**

```python
DELIVERY_CHARS_PER_SECOND = {"neutral": 4.0, "slow": 3.0, "fast": 5.0}
RESULT_PHASE_RANGES = {
    "middle": (0.40, 0.65),
    "late": (0.60, 0.85),
    "end": (0.80, 1.00),
}

def estimate_dialogue_seconds(text: str, delivery: str) -> float:
    rate = DELIVERY_CHARS_PER_SECOND[delivery]
    spoken = sum(1 for char in text if "\u4e00" <= char <= "\u9fff") / rate
    pauses = text.count("，") * 0.25 + sum(text.count(mark) for mark in "。？！") * 0.5
    return math.ceil((spoken + pauses) * 4) / 4

def validate_episode_duration_allocation(segments, episode_target_duration_seconds, allowed_durations):
    issues: list[ValidationIssue] = []
    for index, segment in enumerate(segments):
        duration = segment.get("target_duration_seconds")
        if (
            not isinstance(duration, int) or isinstance(duration, bool)
            or not 4 <= duration <= 15 or float(duration) not in allowed_durations
        ):
            issues.append(ValidationIssue(
                "INVALID_SEGMENT_DURATION",
                "segment duration must be an allowed integer from 4 through 15",
                f"segments[{index}].target_duration_seconds",
            ))
    if sum(item.get("target_duration_seconds", 0) for item in segments) != episode_target_duration_seconds:
        issues.append(ValidationIssue(
            "DURATION_ALLOCATION_INVALID",
            "segment durations must exactly equal the approved episode target",
            "segments",
        ))
    return tuple(issues)
```

`validate_rhythm_plan` must require exact row fields, one row per panel, positive 0.5-second increments, integer `required_information_points >= 1`, one of the three result phases, either `None` or an intentional-hold object, and exact sum to the segment duration.

- [ ] **Step 4: Add `rhythm_plan` to the manifest and upgrade segment validation/call sites**

Change the public signature to:

```python
def validate_segment_plan(
    data: dict,
    project: dict,
    episode_target_duration_seconds: float,
) -> tuple[SegmentManifest, ...]:
```

Call `validate_episode_duration_allocation` before constructing manifests and raise the first `CommandFailure(issue.code, issue.message, {"path": issue.path})`. Validate each row with `validate_rhythm_plan`. Update all call sites in `register_segment_plan`, stage completion, and recovery to pass `snapshot["episodes"][episode_id]["target_duration_seconds"]`. Do not default the third argument, because old callers must be migrated rather than silently bypassing episode-total validation.

- [ ] **Step 5: Upgrade the segment task contract and professional review sidecar**

Add `rhythm_plan` to `required_segment_fields`, publish its five exact child fields, publish `episode_target_duration_seconds`, and replace fixed-duration language with:

```python
"target_duration_seconds": "integer member of allowed_durations_seconds; 4 through 15",
"episode_total": "sum of segment target durations must equal episode_target_duration_seconds",
"segment_count": "dynamic; derive from approved story load and complete micro-action arcs",
```

Add `segment_review.json` beside the existing human-readable `segment_review.md`. Its contract requires `status`, all seven review-evidence fields from the design spec, `issues`, and `suggestions`. Permit `PASS`, `REVISE`, and `BLOCKED_BY_USER_AUTHORIZATION`; require 2–3 suggestions for each issue when status is not `PASS`. Each suggestion contains `suggestion_id`, `insertion_stage`, `visible_change`, `resolved_gap_seconds`, `estimated_time_cost_seconds`, `continuity_impact`, and `story_impact`.

Validate `segment_review.json` during stage completion. If the approved script cannot naturally fill the episode target, require issue code `EPISODE_UNDERWRITTEN`, `upstream_owner: "script"`, status `BLOCKED_BY_USER_AUTHORIZATION`, and 2–3 expansion/reallocation candidates. If it cannot fit, require `EPISODE_OVERLOADED` with the same owner/status and 2–3 cut/merge/reallocation candidates. Candidates remain evidence only and must not alter `segments.json`. For every dialogue estimate, require a `visible_reaction_seconds` value from 0.3 through 1.0 and treat `estimate_dialogue_seconds(...) + visible_reaction_seconds` as the minimum allocated dialogue budget.

- [ ] **Step 6: Run segment tests and checkpoint the task**

Run: `pytest tests/test_temporal_density.py tests/test_segments_storyboards_seedance.py tests/test_kernel.py -q`

Expected: PASS; the existing fixed-duration fixtures are migrated to valid 4–15 second episode totals rather than accommodated by compatibility code.

If inside a Git worktree, run:

```bash
git add ai_manga_workflow/kernel/models.py ai_manga_workflow/services/temporal_density.py ai_manga_workflow/services/segments.py ai_manga_workflow/services/stages.py tests/helpers.py tests/test_temporal_density.py tests/test_segments_storyboards_seedance.py
git commit -m "feat: plan dynamic Seedance segment durations"
```

Otherwise record `Task 2 commit skipped: workspace is not a Git worktree`.

---

### Task 3: Dynamic Storyboard Temporal Plans and Density Linter

**Files:**
- Modify: `ai_manga_workflow/services/temporal_density.py`
- Modify: `ai_manga_workflow/services/storyboards.py:13-64`
- Modify: `ai_manga_workflow/services/stages.py:63-122,1910-2190,2640-3175`
- Create: `skills/seedance-motion-directing/scripts/lint_temporal_plan.py`
- Modify: `tests/helpers.py:121-154`
- Test: `tests/test_storyboard_temporal_plans.py`
- Test: `tests/test_segments_storyboards_seedance.py:436-620`

**Interfaces:**
- Consumes: `SegmentManifest.rhythm_plan` and `RESULT_PHASE_RANGES` from Task 2.
- Produces: `TemporalPlanMetrics`, `validate_storyboard_temporal_plan(panels: list[dict[str, Any]], segment: SegmentManifest) -> tuple[ValidationIssue, ...]`, `measure_temporal_plan(panels: list[dict[str, Any]], duration_seconds: float) -> TemporalPlanMetrics`, and CLI exit codes `0` for valid, `1` for validation issues, `2` for unreadable input.
- `TemporalPlanMetrics` fields are exactly `estimated_result_position: float`, `longest_no_progress_seconds: float`, `last_effective_change_before_end: float`, `repeated_motion_risk: bool`, and `audio_visual_causality: str`.

- [ ] **Step 1: Write failing tests for coverage, result timing, repeated motion, tail dead zones, and intentional holds**

```python
def test_temporal_plan_accepts_gapless_half_second_information_points(segment):
    panels = panels_with_temporal_plan([
        point("ip-001", 0.0, 1.5, "帽檐颤动", "横风增强", "风声随帽檐颤动增强"),
        point("ip-002", 1.5, 3.0, "角色压帽并失衡", "风力超过支撑", "衣料声与失衡同步"),
        point("ip-003", 3.0, 5.0, "帽子脱离头顶", "失衡导致抓握失败", "帽子脱离时出现掠风声"),
        point("ip-004", 5.0, 7.5, "帽子擦过水洼并转向", "水洼边缘改变轨迹", "水花声伴随可见水花"),
        point("ip-005", 7.5, 9.0, "帽子越过右前景出画", "惯性延续", "掠风声随出画减弱"),
    ], result_information_point_id="ip-005")
    assert validate_storyboard_temporal_plan(panels, segment) == ()


def test_temporal_plan_rejects_original_s01_early_result_and_repeated_running(segment):
    panels = panels_with_temporal_plan([
        point("ip-001", 0.0, 5.0, "帽子被吹走", "横风", "帽子脱离时出现风声"),
        point("ip-002", 5.0, 15.0, "两人持续向前跑", "追赶帽子", "持续脚步声"),
    ], result_information_point_id="ip-001")
    issues = validate_storyboard_temporal_plan(panels, segment)
    assert {item.code for item in issues} >= {"EARLY_RESULT", "TAIL_DEAD_ZONE"}


def test_intentional_hold_requires_purpose_and_state_change(segment):
    panels = panels_with_hold({
        "start_seconds": 7.0,
        "end_seconds": 8.5,
        "purpose": "让角色意识到帽子改变方向",
        "before_state": "二人保持追赶",
        "after_state": "二人视线和身体转向水洼",
    })
    assert validate_storyboard_temporal_plan(panels, segment) == ()
```

- [ ] **Step 2: Run the focused tests and confirm temporal validation is absent**

Run: `pytest tests/test_storyboard_temporal_plans.py -q`

Expected: FAIL because panels have no supported `temporal_plan` and the validator is undefined.

- [ ] **Step 3: Implement strict information-point and timeline validation**

Require each panel `temporal_plan` to contain exactly `start_seconds`, `end_seconds`, `information_points`, `result_information_point_id`, and `intentional_hold`. Require each information point to contain exactly `information_point_id`, `phase`, `start_seconds`, `end_seconds`, `visible_change`, `causal_link`, and `audio_visual_link`.

```python
@dataclass(frozen=True, slots=True)
class TemporalPlanMetrics:
    estimated_result_position: float
    longest_no_progress_seconds: float
    last_effective_change_before_end: float
    repeated_motion_risk: bool
    audio_visual_causality: str

def is_half_second(value: Any) -> bool:
    return (
        isinstance(value, (int, float)) and not isinstance(value, bool)
        and math.isfinite(value) and float(value) * 2 == round(float(value) * 2)
    )

def tail_limit(duration_seconds: float) -> float:
    return max(1.0, duration_seconds * 0.15)

def validate_storyboard_temporal_plan(panels, segment):
    issues: list[ValidationIssue] = []
    expected_panel_start = 0.0
    seen_ids: set[str] = set()
    all_points: list[dict[str, Any]] = []
    final_hold_end: float | None = None
    for panel_index, (panel, rhythm) in enumerate(zip(panels, segment.rhythm_plan)):
        path = f"panels[{panel_index}].temporal_plan"
        plan = panel.get("temporal_plan")
        if not isinstance(plan, dict) or set(plan) != {
            "start_seconds", "end_seconds", "information_points",
            "result_information_point_id", "intentional_hold",
        }:
            issues.append(ValidationIssue("TEMPORAL_PLAN_INVALID", "invalid temporal plan fields", path))
            continue
        start, end = plan["start_seconds"], plan["end_seconds"]
        if (
            not is_half_second(start) or not is_half_second(end)
            or start != expected_panel_start or end <= start
            or end - start != rhythm["duration_seconds"]
        ):
            issues.append(ValidationIssue("TEMPORAL_PLAN_INVALID", "panel ranges must be gapless 0.5-second ranges matching rhythm duration", path))
            continue
        points = plan["information_points"]
        hold = plan["intentional_hold"]
        intervals = list(points) if isinstance(points, list) else []
        if hold is not None:
            if (
                not isinstance(hold, dict)
                or set(hold) != {"start_seconds", "end_seconds", "purpose", "before_state", "after_state"}
                or not 0.5 <= hold["end_seconds"] - hold["start_seconds"] <= 2.5
                or any(not hold[key].strip() for key in ("purpose", "before_state", "after_state"))
                or hold["before_state"] == hold["after_state"]
            ):
                issues.append(ValidationIssue("TEMPORAL_PLAN_INVALID", "intentional hold requires purpose, 0.5–2.5 seconds, and a changed after-state", f"{path}.intentional_hold"))
            else:
                intervals.append(hold)
                if hold["end_seconds"] == segment.target_duration_seconds:
                    final_hold_end = hold["end_seconds"]
        cursor = start
        for point_index, point in enumerate(sorted(intervals, key=lambda item: item["start_seconds"])):
            point_path = f"{path}.information_points[{point_index}]"
            if point["start_seconds"] != cursor or point["end_seconds"] <= point["start_seconds"]:
                issues.append(ValidationIssue("TEMPORAL_PLAN_INVALID", "information points and holds must cover the panel without gaps or overlaps", point_path))
            cursor = point["end_seconds"]
        if cursor != end:
            issues.append(ValidationIssue("TEMPORAL_PLAN_INVALID", "temporal coverage must end at the panel boundary", path))
        for point in points:
            point_id = point.get("information_point_id")
            if not isinstance(point_id, str) or not point_id or point_id in seen_ids:
                issues.append(ValidationIssue("TEMPORAL_PLAN_INVALID", "information point IDs must be non-empty and globally unique", path))
            else:
                seen_ids.add(point_id)
                all_points.append(point)
        result = next((item for item in points if item.get("information_point_id") == plan["result_information_point_id"]), None)
        if result is None:
            issues.append(ValidationIssue("TEMPORAL_PLAN_INVALID", "result ID must name an information point in the panel", path))
        else:
            low, high = RESULT_PHASE_RANGES[rhythm["result_target_phase"]]
            result_position = (result["end_seconds"] - start) / (end - start)
            if not low <= result_position <= high:
                issues.append(ValidationIssue("EARLY_RESULT", "result falls outside its approved target phase", path))
        expected_panel_start = end
    if expected_panel_start != segment.target_duration_seconds:
        issues.append(ValidationIssue("TEMPORAL_PLAN_INVALID", "panel timeline must cover the segment", "panels"))
    if all_points:
        last_change = max(point["end_seconds"] for point in all_points)
        if final_hold_end is None and segment.target_duration_seconds - last_change > tail_limit(segment.target_duration_seconds):
            issues.append(ValidationIssue("TAIL_DEAD_ZONE", "last effective change is too far from segment end", "panels"))
        if any(
            point["end_seconds"] - point["start_seconds"] > 4.0
            and any(word in point["visible_change"] for word in ("持续", "一直", "反复"))
            for point in all_points
        ):
            issues.append(ValidationIssue("REPEATED_MOTION_RISK", "one unchanged repeated motion occupies more than four seconds", "panels"))
        if any(not point["causal_link"].strip() or not point["audio_visual_link"].strip() for point in all_points):
            issues.append(ValidationIssue("AUDIO_VISUAL_CAUSALITY_INVALID", "every information point requires visible cause and audiovisual linkage", "panels"))
    return tuple(issues)

def measure_temporal_plan(panels, duration_seconds):
    points = [
        point
        for panel in panels
        for point in panel["temporal_plan"]["information_points"]
    ]
    results = [
        point
        for panel in panels
        for point in panel["temporal_plan"]["information_points"]
        if point["information_point_id"] == panel["temporal_plan"]["result_information_point_id"]
    ]
    ordered = sorted(points, key=lambda item: item["start_seconds"])
    gaps = (
        [ordered[0]["start_seconds"]]
        + [right["start_seconds"] - left["end_seconds"] for left, right in zip(ordered, ordered[1:])]
        + [duration_seconds - ordered[-1]["end_seconds"]]
    )
    last_change = max(point["end_seconds"] for point in points)
    repeated = any(
        point["end_seconds"] - point["start_seconds"] > 4.0
        and any(word in point["visible_change"] for word in ("持续", "一直", "反复"))
        for point in points
    )
    causality = "PASS" if all(
        point["causal_link"].strip() and point["audio_visual_link"].strip()
        for point in points
    ) else "FAIL"
    return TemporalPlanMetrics(
        max(point["end_seconds"] for point in results) / duration_seconds,
        max(gaps),
        duration_seconds - last_change,
        repeated,
        causality,
    )
```

Implement the five stated checks as separate private functions so their issue codes are stable: `TEMPORAL_PLAN_INVALID`, `EARLY_RESULT`, `TAIL_DEAD_ZONE`, `REPEATED_MOTION_RISK`, and `AUDIO_VISUAL_CAUSALITY_INVALID`. Measure each `result_target_phase` inside its own panel range, because each `rhythm_plan` row corresponds to one panel. Allow only `setup`, `development`, `obstacle`, `result`, or `exit` for an information-point `phase`. Treat pure ambience, camera motion, or an adjective without a visible cause/reaction as no progress. Repeated running counts once unless distance, direction, obstacle, posture, relationship, or object state changes.

- [ ] **Step 4: Add the schema to storyboard validation and both storyboard contracts**

Add `temporal_plan` to `PANEL_FIELDS`, call `validate_storyboard_temporal_plan` from `validate_storyboard`, and translate its first error to `CommandFailure`. Update `STORYBOARD_OUTPUT_CONTRACT` with the exact nested fields and 0.5-second rules. Add `storyboard_review.json` beside `storyboard_review.md` with the same evidence/suggestion schema from Task 2, but allow `upstream_owner` values `segment_plan` and `storyboard`.

The task packet must explicitly state that the PNG is a representative formal frame while `temporal_plan` is the approved dynamic process; neither may be a candidate variant.

- [ ] **Step 5: Add a thin deterministic CLI over the production validator**

```python
def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("storyboard_json", type=Path)
    parser.add_argument("segment_json", type=Path)
    args = parser.parse_args(argv)
    try:
        storyboard = json.loads(args.storyboard_json.read_text(encoding="utf-8"))
        segment_data = json.loads(args.segment_json.read_text(encoding="utf-8"))
        segment = SegmentManifest(**segment_data)
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    issues = validate_storyboard_temporal_plan(storyboard["panels"], segment)
    print(json.dumps({"ok": not issues, "issues": [record_to_dict(i) for i in issues]}, ensure_ascii=False))
    return 0 if not issues else 1
```

The Skill script imports production code and contains no duplicate timing rules.

- [ ] **Step 6: Run temporal, storyboard, and linter tests; checkpoint the task**

Run: `pytest tests/test_temporal_density.py tests/test_storyboard_temporal_plans.py tests/test_segments_storyboards_seedance.py -q`

Expected: PASS, including original-s01 failure, intentional-hold pass, and CLI exit-code tests.

If inside a Git worktree, run:

```bash
git add ai_manga_workflow/services/temporal_density.py ai_manga_workflow/services/storyboards.py ai_manga_workflow/services/stages.py skills/seedance-motion-directing/scripts/lint_temporal_plan.py tests/helpers.py tests/test_storyboard_temporal_plans.py tests/test_segments_storyboards_seedance.py
git commit -m "feat: validate dynamic storyboard temporal plans"
```

Otherwise record `Task 3 commit skipped: workspace is not a Git worktree`.

---

### Task 4: Schema-v3 Prompt Bindings, Natural Compiler, and Independent Review

**Files:**
- Modify: `ai_manga_workflow/services/seedance_prompts.py:10-425`
- Modify: `ai_manga_workflow/services/stages.py:124-245,2190-2460,2640-3175`
- Modify: `tests/helpers.py` prompt-source/review fixture builders
- Test: `tests/test_seedance_prompts.py`
- Test: `tests/test_prompt_temporal_bindings.py`
- Test: `tests/test_segments_storyboards_seedance.py:900-1160`

**Interfaces:**
- Consumes: storyboard information-point IDs and `measure_temporal_plan` from Task 3.
- Produces: `PROMPT_SOURCE_SCHEMA_VERSION = "3.0"`, `validate_prompt_source(source, segment, storyboard, character_assets) -> ValidationReport`, unchanged public `compile_seedance_prompt(source) -> str`, and upgraded `validate_prompt_review(review, source_artifact, prompt_artifact, grid_artifact, character_assets) -> ValidationReport`.
- Every dialogue beat has exactly `kind`, `speaker`, `tone`, `text`, and `information_point_ids`; every non-dialogue beat has exactly `kind`, optional `character`, `description`, and `information_point_ids`.

- [ ] **Step 1: Write failing tests for exact bindings, forbidden timing leaks, and compiler stripping**

```python
def test_prompt_source_binds_every_storyboard_information_point_once_or_more():
    source = schema_v3_source()
    report = validate_prompt_source(source, segment(), storyboard(), character_assets())
    assert report.ok
    bound = {
        point_id
        for shot in source["shots"]
        for beat in shot["beats"]
        for point_id in beat["information_point_ids"]
    }
    assert bound == {"ip-001", "ip-002", "ip-003", "ip-004", "ip-005"}


def test_prompt_source_rejects_missing_or_invented_information_point():
    missing = schema_v3_source()
    missing["shots"][0]["beats"][0]["information_point_ids"] = []
    invented = schema_v3_source()
    invented["shots"][0]["beats"][0]["information_point_ids"] = ["ip-999"]
    assert {i.code for i in validate_prompt_source(missing, segment(), storyboard(), character_assets()).errors} == {"INFORMATION_POINT_UNBOUND"}
    assert {i.code for i in validate_prompt_source(invented, segment(), storyboard(), character_assets()).errors} == {"UNAUTHORIZED_STORY_CHANGE"}


@pytest.mark.parametrize("text", ["本镜前2秒压住帽子", "随后2秒开始跑", "最后1秒出画", "第5秒帽子飞走"])
def test_prompt_source_rejects_intra_shot_timing_language(text):
    source = schema_v3_source()
    source["shots"][0]["beats"][0]["description"] = text
    errors = validate_prompt_source(source, segment(), storyboard(), character_assets()).errors
    assert any(item.code == "INTERNAL_TIMING_LEAKED" for item in errors)


def test_compiler_omits_internal_ids_and_preserves_natural_audiovisual_causality():
    prompt = compile_seedance_prompt(schema_v3_source())
    assert "ip-" not in prompt
    assert "temporal_plan" not in prompt
    assert "结果阶段" not in prompt
    assert "风势逐渐增强，帽檐连续颤动" in prompt
    assert "分镜1｜00:00-00:09" in prompt
```

- [ ] **Step 2: Write failing tests for review metrics, issue ownership, and 2–3 user-selectable suggestions**

```python
def test_non_pass_review_requires_evidence_and_two_or_three_suggestions():
    review = review_fixture(status="NEEDS_PANEL_REDRAW")
    review.update({
        "estimated_result_position": 0.33,
        "longest_no_progress_seconds": 8.0,
        "last_effective_change_before_end": 10.0,
        "repeated_motion_risk": True,
        "audio_visual_causality": "脚步声有原因，但重复跑动没有新可见变化",
        "upstream_owner": "storyboard",
        "issues": [{"issue_id": "issue-001", "code": "TAIL_DEAD_ZONE", "evidence": "5–15秒仅持续追跑"}],
        "suggestions": [suggestion("s-001"), suggestion("s-002")],
    })
    assert validate_prompt_review(review, source_artifact(), prompt_artifact(), grid_artifact(), character_assets()).ok
    review["suggestions"] = review["suggestions"][:1]
    assert not validate_prompt_review(review, source_artifact(), prompt_artifact(), grid_artifact(), character_assets()).ok
```

Run: `pytest tests/test_prompt_temporal_bindings.py tests/test_seedance_prompts.py -q`

Expected: FAIL because schema v2 has no information-point binding, timing-leak rule, or required review evidence.

- [ ] **Step 3: Upgrade prompt source validation without a compatibility branch**

Set `PROMPT_SOURCE_SCHEMA_VERSION = "3.0"`. Build the authoritative information-point map from `storyboard["panels"][*]["temporal_plan"]["information_points"]`, require every beat ID to exist in its bound shot/panel, reject an empty binding, reject IDs not present in the storyboard, and require the union of beat bindings to equal the storyboard ID set. Emit only:

- `INFORMATION_POINT_UNBOUND` when approved IDs are absent from beats;
- `UNAUTHORIZED_STORY_CHANGE` when beats contain unknown IDs;
- `INTERNAL_TIMING_LEAKED` for intra-shot scheduling phrases.

Use one compiled regular expression that catches `前/随后/最后/第 + number + 秒` and numeric intra-shot ranges while exempting compiler-owned outer `分镜N｜MM:SS-MM:SS` headers. Do not infer authorization from similar prose.

- [ ] **Step 4: Keep compilation natural and internal-data-free**

Update `_compile_dialogue` and `_compile_visual_beat` to ignore `information_point_ids`; retain the four approved sections and separate `景别`, `构图`, and `运镜手法`. The compiler must not emit an independent sound block. Sound belongs in the causally related action/reaction sentence, such as:

```text
画面内容：风势逐渐增强，帽檐连续颤动，风声随颤动增强。菲比啾比一手压住帽子，突来的横风令他身体失衡，帽子这才脱离头顶。
```

Preserve stable character design only and the current atmosphere fields `style_core`, `visual_tone`, and `color_and_lighting`.

- [ ] **Step 5: Upgrade independent review validation and stage contract**

Require the seven evidence fields for every review status. For non-PASS statuses, require one or more issue rows and 2–3 suggestion rows per referenced issue; validate exact `upstream_owner` values `script`, `segment_plan`, `storyboard`, or `seedance_prompt`. Require each suggestion to state insertion stage, visible change, gap solved, estimated time cost, continuity impact, and story impact. Keep the existing exact prompt/grid/character/shot hash bindings for `PASS` and also require the evidence fields for `PASS`.

Map ownership to routing in the task contract:

```python
UPSTREAM_GATE = {
    "script": "SCRIPT_GATE",
    "segment_plan": "SEGMENT_GATE",
    "storyboard": "STORYBOARD_GATE",
    "seedance_prompt": "STORYBOARD_GATE",
}
```

- [ ] **Step 6: Run prompt and stage regressions; checkpoint the task**

Run: `pytest tests/test_seedance_prompts.py tests/test_prompt_temporal_bindings.py tests/test_segments_storyboards_seedance.py -q`

Expected: PASS; schema-v2 fixtures have been replaced, not accepted conditionally.

If inside a Git worktree, run:

```bash
git add ai_manga_workflow/services/seedance_prompts.py ai_manga_workflow/services/stages.py tests/helpers.py tests/test_seedance_prompts.py tests/test_prompt_temporal_bindings.py tests/test_segments_storyboards_seedance.py
git commit -m "feat: bind Seedance prompts to approved information points"
```

Otherwise record `Task 4 commit skipped: workspace is not a Git worktree`.

---

### Task 5: User-Decision Revision Loop, Invalidation, and v3 Acceptance Project

**Files:**
- Modify: `ai_manga_workflow/cli.py:103-112`
- Modify: `ai_manga_workflow/services/discussions.py:27-35,232-235`
- Modify: `ai_manga_workflow/services/storyboard_revisions.py:451-605`
- Modify: `ai_manga_workflow/services/stages.py:735-958,2640-3180`
- Modify: `ai_manga_workflow/kernel/projections.py:220-330`
- Modify: `ai_manga_workflow/services/approvals.py`
- Create: `tests/fixtures/seedance_temporal/original_s01_failure.json`
- Create: `tests/fixtures/seedance_temporal/revised_s01_pass.json`
- Modify: `tests/test_discussion_and_stages.py`
- Test: `tests/test_seedance_revision_decisions.py`
- Test: `tests/test_seedance_temporal_end_to_end.py`
- Modify: `acceptance_runs/phibee-nuonu-chengdu-v3/project.json`
- Create or copy: `acceptance_runs/phibee-nuonu-chengdu-v3/episodes/ep001/` only through existing workflow commands and explicitly approved gates

**Interfaces:**
- Consumes: existing `record_decision(store, scope_type, scope_id, source, command_id, actor) -> CommandResult`, Task 2–4 review schemas, and current gate/invalidation events.
- Produces: `load_revision_decision(store: ProjectStore, scope_type: str, scope_id: str, review_artifact_id: str) -> dict[str, Any]` and optional `decision_artifact_id: str | None` parameters on revision preparation paths; a revision that references review suggestions must require a decision ID.
- The decision JSON contains exactly `review_artifact_id`, `review_sha256`, `selection_type`, `suggestion_id`, `custom_content`, `allowed_stage`, `allowed_duration_range_seconds`, `locked_entry_state`, `locked_exit_state`, and `locked_story_result`. `selection_type` is `suggestion` or `custom`; exactly one of `suggestion_id` and `custom_content` is populated.

- [ ] **Step 1: Write failing tests for decision authorization and immutable binding**

```python
def test_revision_cannot_apply_review_suggestion_without_user_decision(reviewed_project):
    with pytest.raises(CommandFailure) as error:
        prepare_storyboard_redraw(
            ProjectStore(reviewed_project), "seg-001", "full", None,
            "apply suggestion s-001", False, "redraw-without-decision", "test",
            decision_artifact_id=None,
        )
    assert error.value.code == "USER_DECISION_REQUIRED"


def test_revision_packet_locks_selected_decision_id_and_hash(reviewed_project, decision_artifact_id):
    prepared = prepare_storyboard_redraw(
        ProjectStore(reviewed_project), "seg-001", "full", None,
        "apply suggestion s-001", True, "redraw-with-decision", "test",
        decision_artifact_id=decision_artifact_id,
    )
    packet = read_packet(reviewed_project, prepared)
    decision = ProjectStore(reviewed_project).snapshot()["artifacts"][decision_artifact_id]
    assert packet["revision_decision"] == {
        "artifact_id": decision_artifact_id,
        "sha256": decision["sha256"],
    }
    assert decision["relative_path"] in packet["locked_input_hashes"]
```

Also test stale review hashes, suggestion IDs not present in the review, a stage outside `allowed_stage`, duration outside the approved range, and a custom decision that changes a locked entry state, exit state, or story result.

- [ ] **Step 2: Run decision tests and confirm revisions currently lack decision binding**

Run: `pytest tests/test_seedance_revision_decisions.py -q`

Expected: FAIL because revision preparation does not accept or verify a `DECISION` artifact.

- [ ] **Step 3: Implement decision loading and bind it to all suggestion-driven revision packets**

First allow `discussion-decide --scope segment` in `cli.py` and make `_scope` in `discussions.py` accept an existing segment. Add a CLI test that records a segment decision and confirms its owner is exactly `segment/seg-001`; do not broaden `brief-create` or ordinary discussion scopes.

```python
def load_revision_decision(store, scope_type, scope_id, review_artifact_id):
    snapshot = store.snapshot()
    artifacts = snapshot["artifacts"]
    review = artifacts.get(review_artifact_id)
    if (
        review is None or review.get("owner_type") != scope_type
        or review.get("owner_id") != scope_id
        or review.get("status") in {"STALE", "SUPERSEDED", "REJECTED"}
    ):
        raise CommandFailure("USER_DECISION_REQUIRED", "revision review is not current for this scope")
    review_path = store.root / review["relative_path"]
    if not review_path.is_file() or file_sha256(review_path) != review["sha256"]:
        raise CommandFailure("ARTIFACT_HASH_MISMATCH", "review bytes changed before decision resolution")
    review_body = json.loads(review_path.read_text(encoding="utf-8"))
    suggestion_ids = {item["suggestion_id"] for item in review_body.get("suggestions", [])}
    candidates = [
        item for item in artifacts.values()
        if item.get("artifact_type") == "DECISION"
        and item.get("owner_type") == scope_type
        and item.get("owner_id") == scope_id
        and item.get("status") not in {"STALE", "SUPERSEDED", "REJECTED"}
    ]
    matches: list[dict[str, Any]] = []
    required = {
        "review_artifact_id", "review_sha256", "selection_type", "suggestion_id",
        "custom_content", "allowed_stage", "allowed_duration_range_seconds",
        "locked_entry_state", "locked_exit_state", "locked_story_result",
    }
    for artifact in candidates:
        path = store.root / artifact["relative_path"]
        if not path.is_file() or file_sha256(path) != artifact["sha256"]:
            continue
        body = json.loads(path.read_text(encoding="utf-8"))
        if set(body) != required or body["review_artifact_id"] != review_artifact_id or body["review_sha256"] != review["sha256"]:
            continue
        suggestion_selected = body["selection_type"] == "suggestion" and body["suggestion_id"] in suggestion_ids and body["custom_content"] is None
        custom_selected = body["selection_type"] == "custom" and isinstance(body["custom_content"], str) and bool(body["custom_content"].strip()) and body["suggestion_id"] is None
        if suggestion_selected or custom_selected:
            matches.append({"artifact": artifact, "body": body})
    if len(matches) != 1:
        raise CommandFailure("USER_DECISION_REQUIRED", "exactly one current decision must bind the review ID and hash")
    return matches[0]
```

Do not auto-select the first suggestion. Include the selected decision file in `allowed_input_paths`, `locked_input_hashes`, and `locked_input_artifact_ids`, and add `revision_decision` to the packet/run. A decision authorizes only the declared stage and duration range and is not a gate approval.

- [ ] **Step 4: Verify upstream routing and downstream invalidation with an end-to-end event test**

```python
def test_revised_storyboard_stales_prompt_review_and_storyboard_gate(full_temporal_project):
    before = current_ids(full_temporal_project, "seg-001")
    complete_authorized_storyboard_revision(full_temporal_project)
    snapshot = ProjectStore(full_temporal_project).snapshot()
    assert snapshot["artifacts"][before.prompt_id]["status"] == "STALE"
    assert snapshot["artifacts"][before.prompt_review_id]["status"] == "STALE"
    assert snapshot["approvals"][before.storyboard_gate_id]["status"] == "STALE"


def test_prompt_only_revision_preserves_storyboard_and_stales_prompt_review(full_temporal_project):
    before = current_ids(full_temporal_project, "seg-001")
    complete_authorized_prompt_revision(full_temporal_project)
    snapshot = ProjectStore(full_temporal_project).snapshot()
    assert snapshot["artifacts"][before.storyboard_id]["status"] == "VALIDATED"
    assert snapshot["artifacts"][before.prompt_review_id]["status"] == "STALE"
```

Run: `pytest tests/test_seedance_revision_decisions.py tests/test_seedance_temporal_end_to_end.py tests/test_storyboard_revisions.py -q`

Expected: PASS; script revision invalidates all downstream content, segment revision invalidates storyboard onward, storyboard revision invalidates prompt onward, and prompt revision invalidates review plus `STORYBOARD_GATE` only.

- [ ] **Step 5: Turn v2 s01 into read-only regression fixtures and prove failure/pass behavior**

Extract only the planning facts needed for the test; do not edit v2. `original_s01_failure.json` must encode the result at 5.0 seconds followed by 10.0 seconds of unchanged running and must produce `EARLY_RESULT`, `REPEATED_MOTION_RISK`, and `TAIL_DEAD_ZONE`. `revised_s01_pass.json` must encode at least five causally ordered information points with the last visible change inside the tail limit and must compile without intra-shot timing language.

Run: `pytest tests/test_seedance_temporal_end_to_end.py -q`

Expected: PASS for both the known-failure assertion and corrected-plan assertion.

- [ ] **Step 6: Run full verification before creating v3**

Use `superpowers:verification-before-completion`, then run:

```powershell
pytest -q
rg -n "本镜前[0-9]+秒|随后[0-9]+秒|最后[0-9]+秒|information_point_id|temporal_plan" tests/fixtures/seedance_temporal/revised_s01_pass.json
```

Expected: all tests PASS. The fixture may contain IDs and `temporal_plan` internally, but its compiled prompt assertion proves none are emitted. Do not create v3 while any test is failing.

- [ ] **Step 7: Create the new acceptance project without overwriting v2, then stop at the first unapproved gate**

Use the existing local CLI/event workflow to create `phibee-nuonu-chengdu-v3` with episode target 75 seconds. Set:

```json
"seedance_allowed_durations_seconds": [
  4.0, 5.0, 6.0, 7.0, 8.0, 9.0,
  10.0, 11.0, 12.0, 13.0, 14.0, 15.0
]
```

Run the exact initialization commands from `E:\codex\workFlow`:

```powershell
python -m ai_manga_workflow.cli project-init --root acceptance_runs --name phibee-nuonu-chengdu-v3 --title "菲比啾比与糯糯环游中国（动态节奏验收）" --format "75秒城市单元轻喜剧" --target-audience "全年龄短视频观众" --genre "轻松幽默旅行单元剧" --visual-style "Q版角色置入摄影级真实世界，玩偶尺度20至30厘米" --aspect-ratio "16:9" --resolution "1280x720" --seedance-durations "4,5,6,7,8,9,10,11,12,13,14,15" --command-id phibee-v3-project-init --json
python -m ai_manga_workflow.cli episode-init --project acceptance_runs/phibee-nuonu-chengdu-v3 --episode ep001 --title "帽子飞走了" --duration 75 --command-id phibee-v3-episode-init --json
```

Copy only still-valid user-owned source media from v2 through the repository's existing import/registration commands so v3 receives its own artifact IDs and hashes. Do not copy event logs, approvals, run records, generated prompts, or stale manifests. Verify:

```powershell
Get-FileHash acceptance_runs/phibee-nuonu-chengdu-v2/project.json -Algorithm SHA256
Get-Content acceptance_runs/phibee-nuonu-chengdu-v3/project.json
```

Record the v2 hash before and after; they must match. Stop and request the existing `PROJECT_GATE` approval for v3 before advancing. Subsequent execution must pause at each existing gate and retain the user's decision as the authoritative approval.

- [ ] **Step 8: Final regression, package-boundary check, and checkpoint**

Run:

```powershell
pytest -q
rg --files acceptance_runs/phibee-nuonu-chengdu-v3 | rg "Seedance提示词|多宫格分镜|角色图|project.json|events|artifacts"
```

Expected: full suite PASS; no Seedance task bundle contains files beyond prompt, grid, and role images; v2 remains byte-identical.

If inside a Git worktree, run:

```bash
git add ai_manga_workflow/cli.py ai_manga_workflow/services/discussions.py ai_manga_workflow/services/storyboard_revisions.py ai_manga_workflow/services/stages.py ai_manga_workflow/services/approvals.py ai_manga_workflow/kernel/projections.py tests/test_discussion_and_stages.py tests/fixtures/seedance_temporal tests/test_seedance_revision_decisions.py tests/test_seedance_temporal_end_to_end.py acceptance_runs/phibee-nuonu-chengdu-v3
git commit -m "feat: complete user-authorized Seedance pacing workflow"
```

Otherwise record `Task 5 commit skipped: workspace is not a Git worktree`.

---

## Completion Evidence

The implementation is complete only when all of the following are true:

1. All relevant task packets bind the exact professional identity, Skill version, copied Skill inputs, and their SHA-256 hashes.
2. Mixed integer segment durations from 4–15 seconds can form a dynamic segment count and must exactly equal the approved episode target.
3. The original s01 planning facts fail before prompt generation with early-result/repetition/tail evidence, while the revised facts pass.
4. A final prompt contains natural audiovisual action chains but no intra-shot timing, information-point ID, temporal plan, result phase, or independent sound block.
5. Every non-PASS review identifies one upstream owner and supplies 2–3 unapplied candidate fixes with time, continuity, and story impact.
6. No suggested or custom story change enters a revision packet without a current hash-bound user `DECISION` artifact.
7. Script, segment, storyboard, and prompt revisions stale exactly their defined downstream artifacts and approvals.
8. `pytest -q` passes, v2 is byte-identical, and v3 exists separately with the 4–15 second allowed-duration set and pauses at each existing gate.
