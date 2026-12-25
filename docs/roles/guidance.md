# Role guidance

## User or customer

- Review project purpose, supplied requirements, constraints, and unresolved items.
- Distinguish a requested behavior from an approved implementation.
- Ask that assumptions, source references, and evidence gaps be recorded explicitly.
- Treat dashboards, model output, and task labels as software information, not authority.

## Engineer

- Work from a scoped requirement record and an approved step definition.
- Use typed services and schemas rather than bypassing state checks in templates or one-off scripts.
- Add focused tests for changed authority, lineage, input, migration, and recovery behavior.
- Record failed checks with error type, location, cause, impact, and recovery action.
- Do not present proposed benchmarks as measured results.

## Reviewer

- Check source quality, methodology, relevance, support fidelity, contradictions, and limitations.
- Review the exact workflow definition and input contract independently from its author.
- Separate supported, unresolved, and rejected hypotheses.
- Record rationale and unresolved alternatives rather than forcing a conclusion.

## Approver

- Review the exact step action, method, objective, adapter, inputs, and revision.
- Reject stale, incomplete, or out-of-scope requests.
- Record why approval or rejection was given.
- Do not treat previous approval as release authorization.

## Administrator

- Keep a verified backup and migration record.
- Manage local profiles only through an admin-identified CLI operation after bootstrap.
- Verify database integrity and backup integrity before and after maintenance.
- Document retention, privacy, deployment, and recovery decisions only after authorized project
  requirements supply them.
