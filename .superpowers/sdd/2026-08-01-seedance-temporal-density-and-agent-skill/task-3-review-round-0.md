# Task 3 Review — Initial

Verdict: Needs fixes. Critical 0, Important 4.

1. `temporal_density.py:176,210-216` and linter: wrong types (`phase=[]`, result `end_seconds="bad"`, non-dict rhythm row) leak TypeError/ValueError/AttributeError; production validator must return controlled `TEMPORAL_PLAN_INVALID`, CLI must keep JSON/0-1-2 behavior.
2. `measure_temporal_plan` validates too little and can emit result position >1 or negative tail for invalid plans. Explicitly validate exact fields, positive/in-range intervals, legal result references and metric ranges; invalid input raises clear ValueError.
3. `STORYBOARD_OUTPUT_CONTRACT` and review contract omit global ID uniqueness, per-panel minimum, hold rules, repeated heuristic, representative-frame/dynamic-process semantics, PASS/non-PASS issue/suggestion invariants, finite values, story-changing blocked status, and BLOCKED markdown decision.
4. Mandatory focused coverage is incomplete: add matrix for timing shape/ranges/holds/tail/repeated negatives/metrics errors/review 1-4-unbound-owner-status-nonfinite/wrong types/CLI invalid segment construction, not only syntax errors.

The `seedance.py` extra change is accepted as required gate evidence and does not expand final bundle files.

