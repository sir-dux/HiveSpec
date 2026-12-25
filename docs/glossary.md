# Glossary

- **Approval**: A human decision linked to an exact workflow step, attempt, revision, input set,
  and purpose.
- **Claim**: A project statement that may be linked to evidence and that keeps interpretation and
  uncertainty in separate fields.
- **Content fingerprint**: A stable hash of canonical JSON for the exact approved scope.
- **Correction**: A proposed replacement with a reason and review disposition. A correction does
  not silently rewrite its target.
- **Evidence**: Source text, its locator and kind, provenance notes, verification state, and a
  hash of the immutable source fields.
- **Evidence map**: A traceable set of supporting and non-confirming source records for a
  hypothesis or claim.
- **Human gate**: A checkpoint that requires an authorized human decision before a later operation.
- **Hypothesis**: A bounded alternative marked supported, unresolved, or rejected, with evidence,
  contradictions, verification checks, and risks.
- **Interpretation**: A project-specific explanation that is not presented as source wording.
- **Local operator profile**: A named SQLite record used for role checks and audit attribution; not
  operating-system or network authentication.
- **Provenance**: The origin, locator, method, timestamp, limitations, and supporting fidelity of a
  source record.
- **Scope**: The bounded action, inputs, objective, exclusions, and authority checkpoint for work.
- **Support fidelity**: How directly a source supports a specific wording or claim.
- **Task run**: One request to execute a versioned workflow through sequential, approved steps.
- **Unresolved item**: A required or relevant detail that is not supplied and must not be filled by
  assumption.
