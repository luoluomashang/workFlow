# Task 5 main-agent pending closure

## Why the main agent took over

The first independent Task 5 review found five Important issues. The single
authorized fixer/re-review cycle closed those five issues, but round 2 found
three new pending-transaction integrity issues. Per the repository routing
rule, the work then returned to the main agent rather than dispatching a
second fixer.

## RED evidence

The main agent added focused coverage for:

1. final file-publication gaps followed by a missing external source;
2. final file-publication gaps followed by a changed external source;
3. fabricated, non-committable intents attempting to hide staging and formal
   orphans; and
4. validation of the legitimate intermediate animatic publication-gap state.

The first focused run produced the expected four failures:

```text
4 failed in 16.34s
```

## Root causes and direct corrections

- `final-import` copied the external source before checking its existing
  intent. It now validates the pending intent first and recovers from the
  intent-bound staged or already-published payload without reading,
  overwriting, or deleting a changed/missing external source.
- Intent validation trusted a weak structural shape. `ProjectStore` now uses
  one strict validator from `pending_transaction`, commit recovery, and
  project validation. It requires the complete schema, non-empty valid
  drafts/files, canonical paths, payload hashes, expected-input locks, event
  prefix/actor consistency, and an explicit file binding to either an
  `ARTIFACT_REGISTERED`, `AGENT_RUN_RECORDED` task packet, or the guarded
  project-initialization manifest.
- Initial commits now reject unbound prepared files before writing an intent,
  so the recovery validator and commit path enforce the same rule.
- Animatic recovery now removes `inputs.txt` on every commit/recovery exit
  while preserving only files named by a still-valid transaction intent.

The stricter binding exposed two compatibility cases. The task-packet path
and hash are now bound through `AGENT_RUN_RECORDED`; the low-level recovery
test now uses a real artifact-registration event instead of an unbound NOOP.

## GREEN evidence

Focused closure:

```text
6 passed in 17.13s
```

Task 5 + Task 3:

```text
74 passed in 175.16s
```

Task 4 + Tasks 1–2:

```text
138 passed in 190.24s
```

Final full suite:

```text
212 passed in 362.75s
```

## Final binding hardening

A final read-only review then found that a minimal, incomplete
`ARTIFACT_REGISTERED` payload could still be used as an intent file binding.
The main agent added a second RED case and tightened file-bearing transactions
to require a complete `ArtifactRecord`, matching aggregate/artifact IDs,
existing owner, positive version, canonical hash, exact byte size, and valid
record fields. These checks apply only to commits with prepared files, so
legacy pure-event projection fixtures remain supported.

The first all-suite run exposed two such pure-event fixture regressions
(`211 passed, 2 failed`). After scoping the strict record rule to
file-bearing transactions, the focused closure was:

```text
7 passed in 17.02s
```

The final all-suite result superseding the earlier 212-test run is:

```text
213 passed in 363.35s
```

A subsequent narrow review found one remaining mismatch between an artifact's
declared version and `.vNN` tokens in its formal path. The binding validator
now requires every path version token to equal `ArtifactRecord.version`.
CapCut and delivery file records use their package version, while duplicate
version validation distinguishes legitimate sibling files by package ID and
filename. The added mismatch case and package workflow tests passed, followed
by the final suite:

```text
214 passed in 365.55s
```

Static checks:

```text
python -B -m ruff check --no-cache ai_manga_workflow tests
All checks passed!

PYTHONPYCACHEPREFIX=<external temp> python -B -m compileall -q \
  ai_manga_workflow tests
compileall=passed
```

No Git repository was initialized. The final independent review remains the
acceptance authority for the frozen post-closure candidate.
