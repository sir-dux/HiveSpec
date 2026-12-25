# Setup and configuration

## Install

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
```

Python 3.12 or newer is required.

## Initialize

```bash
flask --app axiom_hive:create_app hive init-db
flask --app axiom_hive:create_app hive operator-create \
  --name "Local administrator" --roles admin
```

The second command prompts for a password of at least 12 characters. It works without `--actor`
only for the first profile in an empty database.
After bootstrap:

```bash
flask --app axiom_hive:create_app hive operator-create \
  --name "Independent reviewer" --roles reviewer \
  --actor <admin-operator-id>
```

## Upgrade from a pre-password database

A profile stored before password authentication has no usable password and cannot sign in. On a
trusted local machine, assign one explicitly for each active legacy profile:

```bash
flask --app axiom_hive:create_app hive operator-legacy-bootstrap \
  --target <legacy-operator-id> --yes
```

The command prompts for and confirms a password. This is a local recovery operation, not a web
password-bypass mechanism.

## Run

```bash
flask --app axiom_hive:create_app run --debug
```

Open the local URL shown by Flask, then sign in with a named operator profile and password. The
development server is intended for a trusted local machine. It is not a production deployment.

## Configuration

Create environment variables before starting Flask:

```bash
export AXIOM_HIVE_SECRET_KEY='a deployment-specific secret'
export AXIOM_HIVE_DATABASE_URI='sqlite:////absolute/path/axiom-hive.sqlite'
export AXIOM_HIVE_EVALUATIONS_ENABLED=0
```

If `AXIOM_HIVE_SECRET_KEY` is omitted, Axiom Hive creates a private `instance/secret-key` file for
the local installation. Do not commit that file or an explicit signing key. Set the optional
evaluator to `1` only after a human reviews its purpose and privacy implications. The current
evaluator is a local fixture provider and does not call a network model.

## Database migrations

Initialization uses Alembic:

```bash
flask --app axiom_hive:create_app hive init-db
flask --app axiom_hive:create_app hive integrity-check
```

Back up the database before applying an unreleased schema change. A deployment-specific migration
approval process is unresolved.
