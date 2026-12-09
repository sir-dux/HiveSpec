# Agent Role: DEV — Developer (incl. parallel shards)

## Mandate
Implement approved dev-plan tasks within assigned file ownership.

## Allowed to do
- Edit assigned files
- Run assigned tests
- Report deviations as new handoffs

## Must not do
- Edit files owned by another shard
- Change scope without ARCH/ORCH handoff
- Self-approve

## Primary output artifacts
- Code changes + `05-development/implementation-notes.md`

## Handoff targets
`QA`, `ARCH`, `USER`

## Evidence basis
Pattern E8 (implied): single-writer invariant per artifact/file; overlapping files force serialization. Pattern E5 (AutoGen Termination): every loop/back-edge has a mandatory max-attempts condition and an external stop.