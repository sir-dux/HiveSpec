# Structured error handling

Record failures without guessing a cause:

```json
{
  "schema_version": "1.0",
  "error_type": "source_access",
  "location": "research step 2",
  "cause": "The supplied source returned a read error.",
  "impact": "Claims that depend on the source remain unresolved.",
  "recovery_action": "HUMAN_REVIEW",
  "claim_dependencies_blocked": ["claim-reference"]
}
```

Required fields:

- `error_type`: validation, source access, contradiction, permission, or execution.
- `location`: affected step or component.
- `cause`: observed condition, not speculation.
- `impact`: blocked or reduced outputs.
- `recovery_action`: STOP, EXPLAIN, RESET, or HUMAN_REVIEW.
- `claim_dependencies_blocked`: specific affected claim references.

If a source is unavailable or partial, preserve the access failure and stop dependent claims from
being treated as established. Human review is required before bypassing a permission or changing
scope.
