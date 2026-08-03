# Task 2 Scoped Re-review — Fix Round 1

1. Wrong-type safety — ADDRESSED.
2. Machine-readable packet contract — ADDRESSED.
3. Mandatory evidence — NOT ADDRESSED:
   - The recovery-target test observes only `[15.0]`, from the initial completion. `segment_plan` pending recovery routes through `_recover_task3_completion`, which replays drafts without re-running `validate_segment_plan`; the nominal lower recovery-validation block is unreachable for this stage.
   - Add recovery revalidation using the approved episode target and assert two calls `[15.0, 15.0]`.
   - Add an independent rejection case for underwritten/overloaded review with `upstream_owner="segment_plan"`; the current test changes only status.

New Critical/Important breakage: none. Verdict: Needs fixes; round 2 required.
