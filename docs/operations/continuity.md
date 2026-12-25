# Administrator continuity

## Routine checks

```bash
flask --app axiom_hive:create_app hive integrity-check
flask --app axiom_hive:create_app hive backup instance/backups/axiom-hive.sqlite
flask --app axiom_hive:create_app hive verify-backup \
  instance/backups/axiom-hive.sqlite
```

Run exports for an independently reviewable JSON record:

```bash
flask --app axiom_hive:create_app hive export-json \
  exports/workspace-YYYYMMDD.json
```

Restore only from a verified backup and only after the responsible administrator approves the
recovery plan:

```bash
flask --app axiom_hive:create_app hive restore \
  instance/backups/axiom-hive.sqlite \
  --actor <admin-operator-id> --yes
```

The command keeps the prior database beside the active database as
`<database-name>.before-restore`. It refuses to overwrite an existing recovery copy.

## Before maintenance

1. Stop the development server or other local process using the database.
2. Create and verify a backup.
3. Record the planned migration, responsible human approver, and rollback method.
4. Rehearse the migration on a copy when the change is significant.
5. Apply the reviewed migration.
6. Re-run integrity, foreign-key, focused, and full tests.
7. Record the result and unresolved issues.

## Recovery

A restore is a consequential administrative operation. Verify the backup first, preserve the
current database, and require a human-approved restore plan. The verified backup check confirms
SQLite integrity, foreign-key references, required tables, and the current Alembic revision. It
does not prove that every record is current or that an external source is authoritative.

Project-specific retention, erasure, privacy, and off-device backup requirements remain unresolved.
