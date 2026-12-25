# Customer-readiness scope

## Ready for a controlled customer workspace

The application provides complete local workflows for:

- secure password sign-in and administrator-managed operator profiles;
- project setup, evidence, claims, corrections, source quality, hypotheses, failures, reviews,
  classifications, coordination, and code-generation records;
- independently reviewed and versioned workflow definitions;
- exact-draft review tokens, fresh step approvals, allowlisted execution, retry, and interruption
  reconciliation;
- human and software audit records with pagination;
- optional fixture evaluation without automatic promotion;
- generated and validated JSON Schemas;
- migration-current integrity checks, exports, backup, verification, and confirmed restore with
  session revocation.

The full automated suite and a clean browser-based sign-in, project, independent publication,
approval, and execution journey were exercised for this implementation.

## Production items that remain separate

This is a single-workspace local application. Before using it as a hosted product, a human must
approve and implement a deployment plan covering HTTPS, a production WSGI server, external
identity/recovery, rate limiting, monitoring, encrypted off-device backups, retention and deletion,
privacy review, incident response, accessibility conformance, capacity testing, and legal or
industry constraints.

These items remain documented as unresolved instead of being silently supplied by software.
