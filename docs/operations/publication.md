# Publication and modification protocol

## Publication

- The workflow author and independent reviewer must be different local profiles.
- The reviewer records a rationale against the exact workflow definition.
- Every executable step still requires a fresh scoped approval.
- Schema examples, setup commands, and tests must pass before a release is proposed.
- Proposed benchmark percentages remain targets unless a recorded run demonstrates the result.
- Release authorization is a distinct human gate, not the outcome of a code-generation or test
  step.

## Modification

- Modify requirements through a new version rather than rewriting a prior record.
- Correct claims through a correction proposal and replacement with preserved links.
- Preserve source fields; create a new evidence record when the source text itself must change.
- Record the cause, affected result, and recovery action for failed validation or execution.
- Regenerate checked-in JSON Schemas after Pydantic boundary changes and run the schema tests.
- Update docs and examples in the same change when commands, states, or terminology change.
