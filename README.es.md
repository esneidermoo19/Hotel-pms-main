<p align="center">
  <img src="app/static/img/logo_gold.png" width="110" alt="Logo de La Orquídea">
</p>

<h1 align="center">Hotel PMS · La Orquídea</h1>

<p align="center">
  Sistema de gestión hotelera hecho con Flask: reservas en línea para los huéspedes<br>
  y recepción, caja, facturación y personal para el equipo del hotel.
</p>

<p align="center">
  <a href="https://github.com/esneidermoo19/Hotel_pms-main/actions/workflows/pytest.yml"><img src="https://github.com/esneidermoo19/Hotel_pms-main/actions/workflows/pytest.yml/badge.svg?branch=main" alt="Estado de las pruebas"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-7A6755" alt="Python 3.10 o superior">
  <img src="https://img.shields.io/badge/Flask-3.1-7A6755" alt="Flask 3.1">
  <img src="https://img.shields.io/badge/PostgreSQL-17-7A6755" alt="PostgreSQL 17">
</p>

<p align="center">
  <a href="README.md">English</a> · <b>Español</b>
</p>

> **Estado:** en desarrollo, todavía no está en producción. El QR y el número de Nequi son de ejemplo. Antes de publicar la app, revisa [la lista de producción](#-antes-de-salir-a-producción).

## Contenido

- [Qué hace](#-qué-hace)
- [Roles y accesos](#-roles-y-accesos)
- [Tecnologías](#-tecnologías)
- [Instalación local](#-instalación-local)
- [Variables de entorno](#-variables-de-entorno)
- [Docker](#-docker)
- [Pruebas](#-pruebas)
- [Migraciones](#-migraciones)
- [Estructura del proyecto](#-estructura-del-proyecto)
- [Antes de salir a producción](#-antes-de-salir-a-producción)

## <img src="docs/iconos/sparkles.svg" width="22" height="22" alt=""> Qué hace

| Módulo | Descripción |
|---|---|
| <img src="docs/iconos/calendar-check.svg" width="20" height="20" alt=""> &nbsp;**Reservas en línea** | El huésped elige habitación y fechas, paga con Nequi o en efectivo y recibe un código. Puede reservar sin crear cuenta y cancelar con ese código. |
| <img src="docs/iconos/concierge-bell.svg" width="20" height="20" alt=""> &nbsp;**Recepción** | Check-in, reservas en el mostrador, verificación de pagos de Nequi y estado de cada habitación. |
| <img src="docs/iconos/bed-double.svg" width="20" height="20" alt=""> &nbsp;**Habitaciones** | Alta y edición con fotos, precio por noche, capacidad y servicios. |
| <img src="docs/iconos/utensils.svg" width="20" height="20" alt=""> &nbsp;**Caja y consumos** | Carga consumos a la reserva y los suma al total de la estancia. |
| <img src="docs/iconos/receipt.svg" width="20" height="20" alt=""> &nbsp;**Facturación** | Factura el saldo pendiente al cobrar o hacer el checkout, con versión para imprimir y envío por correo. |
| <img src="docs/iconos/clock.svg" width="20" height="20" alt=""> &nbsp;**Personal y turnos** | Fichas de empleados, entrada y salida, y reporte de horas. |
| <img src="docs/iconos/chart-column.svg" width="20" height="20" alt=""> &nbsp;**Reportes** | Resumen diario, historial de reservas y directorio de clientes. |
| <img src="docs/iconos/mail.svg" width="20" height="20" alt=""> &nbsp;**Correos** | Confirmación y cancelación de reservas. Si el correo falla, la reserva se guarda igual. |
| <img src="docs/iconos/shield-check.svg" width="20" height="20" alt=""> &nbsp;**Seguridad** | Contraseñas cifradas con hash, protección CSRF, bloqueo de 15 minutos tras 5 intentos fallidos de acceso y registro de accesos del personal. Los comprobantes de pago solo los abre el personal. |

## <img src="docs/iconos/users.svg" width="22" height="22" alt=""> Roles y accesos

| Rol | Entra por | Puede usar |
|---|---|---|
| **Huésped** | `/huespedes/` | Reservar, pagar, ver sus reservas y cancelarlas |
| **Personal** (recepción y demás cargos) | `/staff/login` | Recepción, caja, consumos, facturación, clientes, historial y su turno |
| **Administrador** | `/staff/login` | Todo lo anterior, más habitaciones, usuarios, empleados, horarios, resumen diario y configuración del hotel |

## <img src="docs/iconos/layers.svg" width="22" height="22" alt=""> Tecnologías

- **Backend:** Python, Flask 3.1, Flask-Login, Flask-WTF, Flask-Mail
- **Datos:** SQLAlchemy y Flask-Migrate, con SQLite en local y PostgreSQL en el servidor
- **Interfaz:** plantillas Jinja2, CSS y JavaScript propios
- **Pruebas:** Pytest y Playwright, ejecutadas en GitHub Actions
- **Despliegue:** Docker, Gunicorn y Docker Compose, preparado para Coolify

## <img src="docs/iconos/rocket.svg" width="22" height="22" alt=""> Instalación local

Necesitas **Python 3.10 o superior** y **Git**. En local se usa SQLite, así que no hay que instalar una base de datos.

**1. Clona el repositorio**

```bash
git clone https://github.com/esneidermoo19/Hotel_pms-main.git
cd Hotel_pms-main
```

**2. Crea y activa el entorno virtual**

En Linux o macOS:

```bash
python3 -m venv venv
source venv/bin/activate
```

En Windows (PowerShell):

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

**3. Instala las dependencias**

```bash
pip install -r requirements.txt
```

**4. Crea un archivo `.env`** en la raíz del proyecto con este contenido y elige tus propias contraseñas:

```env
DATABASE_URL=sqlite:///hotel.db
SECRET_KEY=escribe-una-clave-larga
FLASK_ENV=development
ADMIN_EDWIN_PASS=elige-una-contraseña
RECEP_ANA_PASS=elige-otra-contraseña
```

> No copies `.env.example` tal cual para trabajar en local: su `DATABASE_URL` apunta al PostgreSQL de Docker.

**5. Inicia la aplicación**

```bash
python run.py
```

El primer arranque crea la base de datos en `instance/hotel.db`, seis habitaciones de ejemplo y los usuarios cuya contraseña hayas definido.

| Página | Dirección | Usuario inicial |
|---|---|---|
| Huéspedes | <http://localhost:5000> | No hace falta |
| Administración | <http://localhost:5000/staff/login> | `edwin` |
| Recepción | <http://localhost:5000/staff/login> | `ana` |

## <img src="docs/iconos/settings.svg" width="22" height="22" alt=""> Variables de entorno

La lista completa está en [`.env.example`](.env.example). Nunca subas tu archivo `.env` al repositorio.

| Variable | Para qué sirve |
|---|---|
| `DATABASE_URL` | Conexión a la base de datos. Si falta, se usa SQLite. |
| `SECRET_KEY` | Firma las sesiones. Es obligatoria con `FLASK_ENV=production`. |
| `ADMIN_JHONNY_PASS`, `ADMIN_EDWIN_PASS`, `RECEP_ANA_PASS` | Contraseñas de los usuarios iniciales `jhonny`, `edwin` y `ana`. Sin contraseña, el usuario no se crea. |
| `MAIL_USERNAME`, `MAIL_PASSWORD` | Cuenta que envía los correos. En Gmail se usa una [contraseña de aplicación](https://myaccount.google.com/apppasswords). |
| `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USE_TLS`, `MAIL_USE_SSL`, `MAIL_DEFAULT_SENDER` | Servidor de correo y remitente. |
| `TRUST_PROXY` | Ponla en `true` solo si hay un proxy de confianza delante, como Coolify, Cloudflare o Nginx. |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Base de datos de Docker Compose. |

Para generar una `SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

## <img src="docs/iconos/container.svg" width="22" height="22" alt=""> Docker

`docker-compose.yml` levanta la app, PostgreSQL 17 y un servicio de copias de seguridad diarias. Está pensado para Coolify, que aporta la red `coolify` y el proxy.

```bash
cp .env.example .env              # cambia todos los valores CHANGE_ME
docker network create coolify     # solo si la red no existe
docker compose up -d --build
```

El archivo no publica ningún puerto: a la app se llega por el proxy. Para abrirla en `localhost:5000` sin proxy, crea un `docker-compose.override.yml`:

```yaml
services:
  app:
    ports:
      - "5000:5000"
```

`/health` responde `{"status": "healthy"}` cuando la app está en marcha.

## <img src="docs/iconos/flask-conical.svg" width="22" height="22" alt=""> Pruebas

```bash
pytest --ignore=tests/ui          # unitarias y de extremo a extremo
```

Las pruebas de interfaz usan un navegador real y levantan su propio servidor:

```bash
pip install pytest-playwright
playwright install chromium
pytest tests/ui -m ui --no-cov
```

GitHub Actions ejecuta todas en cada pull request a `main` y comprueba las migraciones con PostgreSQL.

## <img src="docs/iconos/database.svg" width="22" height="22" alt=""> Migraciones

En una instalación nueva no hacen falta: `run.py` crea las tablas completas. Las migraciones son para una base **PostgreSQL** que ya existía con el esquema anterior. Haz una copia de seguridad antes de aplicarlas. El detalle de cada una está en [`migrations/README.es.md`](migrations/README.es.md).

```bash
python scripts/preflight_check.py             # solo lee, avisa si hay bloqueos
python -m flask --app app:create_app db upgrade
```

## <img src="docs/iconos/folder-tree.svg" width="22" height="22" alt=""> Estructura del proyecto

```text
Hotel_pms-main/
├── app/
│   ├── config.py        Configuración y variables de entorno
│   ├── models/          Tablas de la base de datos
│   ├── routes/          Páginas y acciones de cada módulo
│   ├── services/        Reglas de reservas, facturación, turnos y correo
│   ├── helpers/         Permisos, seguridad y manejo de errores
│   ├── templates/       Vistas HTML (Jinja2)
│   └── static/          CSS, JavaScript e imágenes
├── docs/iconos/         Iconos de la documentación
├── migrations/          Migraciones de Alembic para PostgreSQL
├── scripts/             Tareas de mantenimiento
├── tests/               Pruebas unitarias, e2e y de interfaz
├── docker-compose.yml   App, PostgreSQL y copias de seguridad
├── Dockerfile           Imagen de la app con Gunicorn
└── run.py               Arranque y datos iniciales
```

## <img src="docs/iconos/triangle-alert.svg" width="22" height="22" alt=""> Antes de salir a producción

- [ ] Cambiar el QR de ejemplo, `app/static/img/qr_nequi.png`, por el QR real.
- [ ] Cambiar el número de Nequi y los datos del hotel en **Configuración**.
- [ ] Definir una `SECRET_KEY` propia y contraseñas nuevas para los usuarios iniciales.
- [ ] Configurar el correo y hacer una reserva de prueba.
- [ ] Comprobar que la copia de seguridad se crea y se puede restaurar.

---

<sub>Iconos de [Lucide](https://lucide.dev), con [licencia ISC](docs/iconos/LICENSE).</sub>
