# Research Approach

## Sources to consult
- agent-workflow.json (workspace)
- .kilo2/plans/1796819291774-agent-workflow-task-research-development.md
- PowerShell ZIP search over Desktop, Downloads, Documents
- python --version

## Candidate approaches
- Extend agent-workflow.json with Stage 4 and implement templates, gates, catalog, and runner as new stdlib code (selected)
- Extract AxiomHive and Cerberus archives and merge their modules literally (blocked: archives not present on this machine)

## Decision criteria

Select the approach that satisfies every acceptance criterion with the
fewest unverified claims.

## Recommended approach

Extend agent-workflow.json with a verification-delivery stage; recreate the plan-described lifecycle artifacts as new stdlib-only code in this repo; run one end-to-end pilot and record gate outcomes in the delivery record.
