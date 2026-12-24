"""Turnos laborales: un solo turno abierto por empleado."""
from datetime import datetime, timedelta

from app import db
from app.models import TurnoEmpleado

# Permite turnos que cruzan la medianoche sin retomar uno olvidado hace días.
DURACION_MAXIMA = timedelta(hours=24)


def turno_abierto(empleado_id):
    return TurnoEmpleado.query.filter(
        TurnoEmpleado.empleado_id == empleado_id,
        TurnoEmpleado.hora_salida.is_(None),
        TurnoEmpleado.hora_entrada >= datetime.now() - DURACION_MAXIMA,
    ).order_by(TurnoEmpleado.hora_entrada.desc()).first()


def abrir_turno(empleado):
    """Devuelve (turno, creado). No duplica el turno si ya hay uno abierto."""
    turno = turno_abierto(empleado.id)
    if turno:
        return turno, False
    ahora = datetime.now()
    turno = TurnoEmpleado(
        empleado_id=empleado.id,
        fecha=ahora.date(),
        hora_entrada=ahora,
        estado='activo',
    )
    empleado.hora_entrada = ahora
    empleado.hora_salida = None
    db.session.add(turno)
    return turno, True


def cerrar_turno(turno):
    turno.hora_salida = datetime.now()
    turno.horas = turno.calcular_horas()
    turno.estado = 'completado'
    if turno.empleado:
        turno.empleado.hora_salida = turno.hora_salida
    return turno
