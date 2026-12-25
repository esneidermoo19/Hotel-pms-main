# Database migrations

**English** · [Español](README.es.md)

Alembic (Flask-Migrate) migrations for PostgreSQL. They are designed to update an existing database with minimal locking. A new installation does not need them, as the [main README](../README.md#-migrations) explains.

## <img src="../docs/iconos/layers.svg" width="22" height="22" alt=""> What each revision does

| Revision | Table | Change |
|---|---|---|
| `20260928_01` | `user` | Adds `telefono_normalizado`, which is nullable to avoid locking the table. |
| `20260928_02` | `habitacion` | Creates an index on `estado` with `CREATE INDEX CONCURRENTLY`, without holding up writes. |
| `20260928_03` | `empleado` | Adds `documento_identidad_v2`. The app writes the ID document to both columns. |
| `20260928_04` | `reservacion` | Adds the foreign key to `user` as `NOT VALID`, without checking old rows. |
| `20260928_05` | `reservacion` | Validates that foreign key with `VALIDATE CONSTRAINT`. |
| `20260928_06` | `factura` | Adds `referencia_auditoria` and fills it in batches of 100 records. |

## <img src="../docs/iconos/database.svg" width="22" height="22" alt=""> How to apply them

`DATABASE_URL` must point to PostgreSQL. Make a backup before you start.

**1. Check that the database is free.** The script is read-only. It stops if it finds locks, long-running queries or idle open transactions:

```bash
python scripts/preflight_check.py
```

**2. Apply the migrations**

```bash
python -m flask --app app:create_app db upgrade
```

**3. Verify the result**

```bash
python -m flask --app app:create_app db heads   # must show a single head
python -m flask --app app:create_app db check   # compares the models with the database
```
