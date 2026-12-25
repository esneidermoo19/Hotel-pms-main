# Migraciones de la base de datos

[English](README.md) · **Español**

Migraciones de Alembic (Flask-Migrate) para PostgreSQL. Están pensadas para actualizar una base existente con el mínimo de bloqueos. Una instalación nueva no las necesita, como explica el [README principal](../README.es.md#-migraciones).

## <img src="../docs/iconos/layers.svg" width="22" height="22" alt=""> Qué hace cada revisión

| Revisión | Tabla | Cambio |
|---|---|---|
| `20260928_01` | `user` | Añade `telefono_normalizado`, que admite nulos para no bloquear la tabla. |
| `20260928_02` | `habitacion` | Crea un índice por `estado` con `CREATE INDEX CONCURRENTLY`, sin frenar las escrituras. |
| `20260928_03` | `empleado` | Añade `documento_identidad_v2`. La app escribe el documento en las dos columnas. |
| `20260928_04` | `reservacion` | Añade la clave foránea hacia `user` como `NOT VALID`, sin revisar las filas antiguas. |
| `20260928_05` | `reservacion` | Valida esa clave foránea con `VALIDATE CONSTRAINT`. |
| `20260928_06` | `factura` | Añade `referencia_auditoria` y la rellena en lotes de 100 registros. |

## <img src="../docs/iconos/database.svg" width="22" height="22" alt=""> Cómo aplicarlas

`DATABASE_URL` debe apuntar a PostgreSQL. Haz una copia de seguridad antes de empezar.

**1. Comprueba que la base está libre.** El script solo lee. Se detiene si encuentra bloqueos, consultas largas o transacciones abiertas sin actividad:

```bash
python scripts/preflight_check.py
```

**2. Aplica las migraciones**

```bash
python -m flask --app app:create_app db upgrade
```

**3. Verifica el resultado**

```bash
python -m flask --app app:create_app db heads   # debe mostrar una sola cabeza
python -m flask --app app:create_app db check   # compara los modelos con la base
```
