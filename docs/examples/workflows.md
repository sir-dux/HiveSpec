# Examples

## Evidence, claim, and interpretation

In the web interface:

1. Create a project with a clear purpose.
2. Add a source record containing its locator, source text, kind, and provenance notes.
3. Add a claim using the exact statement you intend to assess.
4. Put interpretation in the separate interpretation field.
5. Record uncertainty or missing corroboration explicitly.
6. Link only evidence from the same project.
7. Ask an independent reviewer to record a verification decision.

## Source-quality and hypothesis records

Use the project page's JSON forms to record:

- source title, locator, provenance, currency, method, relevance, limitations, support fidelity,
  visibility, access state, and record time;
- a bounded hypothesis, supported and non-confirming evidence, assumptions, contradictions,
  verification checks, risks, unresolved items, and human review disposition;
- a structured failure with type, location, observed cause, impact, blocked claim references, and
  recovery action.

These records describe evidence and review boundaries. They do not establish a factual conclusion
or authorize execution by themselves.

## Bounded one-step workflow

```json
{
  "name": "Record reviewed scope",
  "purpose": "Preserve one approved scope statement.",
  "steps": [
    {
      "action": "Record scope",
      "method": "Return one reviewed local note.",
      "objective": "Preserve the approved input without external effects.",
      "required_role": "approver",
      "adapter": "record_note",
      "input_schema": {
        "type": "object",
        "properties": {
          "note": {
            "type": "string",
            "minLength": 1
          }
        },
        "required": ["note"],
        "additionalProperties": false
      },
      "allow_self_approval": false
    }
  ]
}
```

The author creates the draft. A different reviewer publishes it. A request supplies:

```json
{
  "1": {
    "note": "The exact scope approved by the human reviewer."
  }
}
```

An approver then records a decision. An execution-capable operator may run only the approved step.
Changing the note after approval makes the approval stale.

## Schema regeneration

```bash
.venv/bin/python scripts/generate_schemas.py
```

The command writes Draft 2020-12 schemas under `schemas/`. The test suite checks that these files
exactly match the Pydantic models.
