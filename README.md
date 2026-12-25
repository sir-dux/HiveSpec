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

The first profile is a bootstrap for a new local database; the command prompts for a password of at
least 12 characters. Later profile creation requires `--actor <admin-operator-id>`. Profiles use
password authentication and role checks. A production deployment still requires HTTPS, hardened
session settings, rate limiting, monitoring, and an approved deployment design.

When upgrading a database created before password authentication, an administrator with trusted
local access must run `hive operator-legacy-bootstrap --target <operator-id> --yes` once for each
legacy profile and assign a password. Normal web sign-in cannot bypass that migration step.

## Administrative commands

```bash
flask --app axiom_hive:create_app hive operator-list
flask --app axiom_hive:create_app hive operator-password \
  --actor <operator-id> --target <operator-id>
flask --app axiom_hive:create_app hive integrity-check
flask --app axiom_hive:create_app hive export-json exports/workspace.json
flask --app axiom_hive:create_app hive backup instance/backups/axiom-hive.sqlite
flask --app axiom_hive:create_app hive verify-backup instance/backups/axiom-hive.sqlite
flask --app axiom_hive:create_app hive restore instance/backups/axiom-hive.sqlite \
  --actor <admin-operator-id> --yes
flask --app axiom_hive:create_app hive reconcile-runs \
  --actor <admin-operator-id> --older-than-minutes 30
```

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `AXIOM_HIVE_DATABASE_URI` | local `instance/axiom-hive.sqlite` | SQLAlchemy database URI |
| `AXIOM_HIVE_SECRET_KEY` | generated `instance/secret-key` file | Flask session-signing key; set explicitly for managed deployments |
| `AXIOM_HIVE_EVALUATIONS_ENABLED` | `0` | Set to `1` only to enable the local fixture evaluator |

Do not expose the development server to an untrusted network. Use a production WSGI server behind
HTTPS. Production monitoring, password recovery, rate limiting, privacy, retention, and deployment
requirements remain unresolved and require a separate human-approved specification.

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
- [Customer-readiness scope](docs/customer-readiness.md)
- [Error reporting](docs/operations/errors.md)
- [Unresolved requirements](docs/unresolved.md)
