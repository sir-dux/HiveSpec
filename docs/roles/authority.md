# Authority model

Axiom Hive is support software. It does not have independent decision-making authority. A role
label describes work a profile may perform; it does not grant real-world authority outside the
configured local application.

## Roles

| Role | Application capability |
| --- | --- |
| observer | Read records |
| contributor | Create draft records and request bounded task runs |
| reviewer | Record reviews and publish another operator's workflow definition |
| approver | Approve or reject an exact step scope |
| executor | Request and run an already-approved local adapter |
| admin | Local administrative capabilities and the other listed capabilities |

Operators are password-authenticated local profiles stored in SQLite. Password hashes, role
checks, and signed sessions apply inside this application; they do not authenticate an
operating-system user. The first profile bootstraps the workspace as an admin. Every later profile
requires an existing admin command actor.

## Required separation

- Workflow publication requires an operator other than the author.
- A step requiring independent approval rejects the requesting operator's own approval.
- Approval captures the task, workflow and step identifiers, revision, attempt, inputs, and
  adapter definition in a content fingerprint.
- Model output is never an approval and cannot change evidence or claim status.
- Human decisions use `actor_type=human`; computed transitions and results use
  `actor_type=software`.
- Research, analysis, development, execution, and release authorization are separate gate records.
  A completed earlier gate does not satisfy a later gate.

## Human checkpoint

Before a consequential operation, the designated human should review the exact task, method,
objective, expected effect, unresolved items, input scope, evidence, and result of relevant tests.
If the material is insufficient or approval is not supplied, the state remains blocked or
unresolved.
