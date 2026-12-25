# Axiom Hive

A local Flask/SQLite reference workspace for projects, evidence, claims, corrections, workflows,
step approvals, task runs, coordination records, reviews, classifications, model-evaluation
records, and append-only audit events.

The software supports human review and recordkeeping. It does not grant authority, replace an
authorized decision-maker, or establish that a generated result is factually correct. A workflow
step can execute only after an active named operator records an approval for its exact inputs and
step revision.

## Authorship

This repository was created and authored by Nicholas Grossi with GitHub Copilot used as a support
tool. Human authors retain design and authorship responsibility; GitHub Copilot cannot
independently create designs or assume human authorship, authority, or final approval.

## Current scope

The repository implements:

- strict project-requirement and code-generation records;
- versioned project requirements, code-generation requests, source-quality indexes,
  competing hypotheses, and structured failure records;
- immutable source evidence text with a content hash;
- separate claim statements, interpretations, uncertainty, and evidence links;
- correction lineage without rewriting the original claim;
- independent workflow publication review;
- sequential task runs with fresh approvals for each step;
- allowlisted local operations, dry-run previews, and no generic command adapter;
- distinct human and software audit events;
- an optional, disabled-by-default fixture model-evaluation pipeline;
- checked-in Draft 2020-12 JSON Schemas and examples;
- a server-rendered operator interface and an administrative CLI.

The supplied Axiom Hive, HiveSpec, Workforce Spec, and Cerberus descriptions are design references.
This repository does not establish that those separate projects share one runtime or that all
stated historical test results were independently rerun.

## Quick start

Requirements: Python 3.12 or newer.

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
flask --app axiom_hive:create_app hive init-db
flask --app axiom_hive:create_app hive operator-create \
  --name "Local administrator" --roles admin
flask --app axiom_hive:create_app run --debug
```

The first profile is a bootstrap for a new local database. Later profile creation requires
`--actor <admin-operator-id>`. Local profiles provide accountability and role checks; they are not
password authentication or a defense against another operating-system user on the same machine.

## Administrative commands

```bash
flask --app axiom_hive:create_app hive operator-list
flask --app axiom_hive:create_app hive integrity-check
flask --app axiom_hive:create_app hive export-json exports/workspace.json
flask --app axiom_hive:create_app hive backup instance/backups/axiom-hive.sqlite
flask --app axiom_hive:create_app hive verify-backup instance/backups/axiom-hive.sqlite
```

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `AXIOM_HIVE_DATABASE_URI` | local `instance/axiom-hive.sqlite` | SQLAlchemy database URI |
| `AXIOM_HIVE_SECRET_KEY` | development-only value | Flask session-signing key; replace for non-development use |
| `AXIOM_HIVE_EVALUATIONS_ENABLED` | `0` | Set to `1` only to enable the local fixture evaluator |

Do not expose the development server to an untrusted network. A production authentication,
authorization, privacy, retention, and deployment design remains unresolved and requires a
separate human-approved specification.

## Repository layout

```text
axiom_hive/
  axiom_hive/
    domain/       data model, authority rules, error types, fingerprints
    schemas/      strict Pydantic record models
    services/     shared web/CLI operations and workflow state transitions
    web/          Flask routes and local operator selection
    static/       interface styles
    templates/    server-rendered pages
  docs/            architecture, roles, operations, examples, glossary
  migrations/      Alembic schema history
  schemas/         generated Draft 2020-12 JSON Schemas and examples
  scripts/         schema generation
  tests/           unit and integration verification
```

## Verification

```bash
.venv/bin/python scripts/generate_schemas.py
.venv/bin/pytest
.venv/bin/ruff check .
```

Generated schemas must remain equal to the strict Pydantic models. Proposed benchmark percentages
from supplied design materials are targets, not measured results.

## Documentation

- [Setup and configuration](docs/setup.md)
- [Architecture overview](docs/architecture/overview.md)
- [Role guidance](docs/roles/guidance.md)
- [Authority model](docs/roles/authority.md)
- [Examples](docs/examples/workflows.md)
- [Glossary](docs/glossary.md)
- [Tag and workflow distinctions](docs/reference/tag-systems.md)
- [Project protocols](docs/operations/project.md)
- [Publication and modification](docs/operations/publication.md)
- [Administrator continuity](docs/operations/continuity.md)
- [Error reporting](docs/operations/errors.md)
- [Unresolved requirements](docs/unresolved.md)
