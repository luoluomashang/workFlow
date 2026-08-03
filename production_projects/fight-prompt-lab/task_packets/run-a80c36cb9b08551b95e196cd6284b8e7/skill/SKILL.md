---
name: seedance-motion-directing
description: Use when planning short-form segment rhythm, choreographing dynamic storyboards, compiling Seedance audiovisual prompts, or independently reviewing temporal density and generation feasibility.
---

# Seedance Motion Directing

Use the exact role prompt for the current stage, then load only its routed references.

| Stage | Load |
| --- | --- |
| `segment_plan` | [role](references/professional-role-prompts.md), [visible action](references/dramaturgy-and-visible-action.md), [density](references/information-density.md), [causality](references/audiovisual-causality.md) |
| `storyboard` | [role](references/professional-role-prompts.md), [visible action](references/dramaturgy-and-visible-action.md), [density](references/information-density.md), [dynamic boards](references/dynamic-storyboard.md), [causality](references/audiovisual-causality.md) |
| `seedance_prompt_preflight` | [role](references/professional-role-prompts.md), [prompt grammar](references/seedance-prompt-grammar.md), [causality](references/audiovisual-causality.md), [local analysis](references/reference-prompt-analysis.md) |
| `seedance_prompt` | [role](references/professional-role-prompts.md), [prompt grammar](references/seedance-prompt-grammar.md), [causality](references/audiovisual-causality.md), [local analysis](references/reference-prompt-analysis.md) |
| `seedance_review` | [role](references/professional-role-prompts.md), [review rubric](references/review-rubric.md), [prompt grammar](references/seedance-prompt-grammar.md), [causality](references/audiovisual-causality.md), [local analysis](references/reference-prompt-analysis.md) |

Always load [source attribution](references/source-attribution.md). Use [examples](examples/) only for the matching failure pattern.

Core boundary: information is a visible state change. Do not invent an event, goal, result, or dialogue intention. Story-changing repairs return 2–3 candidates and wait for a hash-bound user decision.

`seedance_prompt_preflight` is a draft-only prompt pass bound to approved segment rhythms and character assets. Its provisional `preflight-beat-*` bindings must never be presented as formal storyboard evidence, a `STORYBOARD_GATE` input, or a generation package input.
