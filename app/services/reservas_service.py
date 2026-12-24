"""Reglas compartidas de reservas: disponibilidad, ocupación y consumos."""
from datetime import datetime, time
from decimal import Decimal, InvalidOperation

from app import db
from app.models import ConsumoPOS, Empleado, Reservacion

# Estados que apartan la habitación en sus fechas. 'pendiente_pago' queda fuera
# porque una reserva abandonada antes de pagar bloquearía las fechas; por eso la
# disponibilidad se vuelve a comprobar al confirmar el pago.
ESTADOS_BLOQUEAN = ('activa', 'checkin', 'pendiente_verificacion', 'facturada')
ESTADOS_ESTANCIA = ('activa', 'checkin', 'facturada')
ESTADOS_CERRADOS = ('cancelada', 'completada', 'finalizada')


class ReservaError(ValueError):
    """Error de negocio con un mensaje apto para mostrar al usuario."""


def buscar_conflicto(habitacion_id, inicio, fin, excluir_id=None):
    """Primera reserva que se cruza con el rango.

    La salida no cuenta como noche ocupada: otro huésped puede entrar ese día.
    """
    inicio = datetime.combine(inicio, time.min)
    fin = datetime.combine(fin, time.min)
    query = Reservacion.query.filter(
        Reservacion.habitacion_id == habitacion_id,
        Reservacion.estado.in_(ESTADOS_BLOQUEAN),
        Reservacion.fecha_inicio < fin,
        Reservacion.fecha_fin > inicio,
    )
    if excluir_id is not None:
        query = query.filter(Reservacion.id != excluir_id)
    return query.order_by(Reservacion.fecha_inicio).first()


def reserva_actual(habitacion):
    """Reserva del huésped que ocupa hoy la habitación, no la última creada."""
    hoy = datetime.now().date()
    reservas = Reservacion.query.filter(
        Reservacion.habitacion_id == habitacion.id,
        Reservacion.estado.in_(ESTADOS_ESTANCIA),
    ).all()
    iniciadas = [r for r in reservas if r.fecha_inicio.date() <= hoy]
    if iniciadas:
        # Quien sigue alojado va antes que quien llega hoy a la misma habitación.
        def prioridad(r):
            alojado = r.estado == 'checkin' or (r.estado == 'facturada' and r.fecha_fin.date() >= hoy)
            return alojado, r.fecha_inicio, r.id
        return max(iniciadas, key=prioridad)
    en_casa = [r for r in reservas if r.estado == 'checkin']
    return min(en_casa, key=lambda r: r.fecha_inicio) if en_casa else None


def cancelar_reserva(reserva):
    """Cancela y libera la habitación solo si la ocupaba esta misma reserva."""
    habitacion = reserva.habitacion
    if habitacion and habitacion.estado == 'Ocupada':
        actual = reserva_actual(habitacion)
        if actual and actual.id == reserva.id:
            habitacion.estado = 'Disponible'
    reserva.estado = 'cancelada'


def cambiar_estado_habitacion(habitacion, nuevo_estado):
    """Cambia el estado y, al desocupar, cierra la estancia que ya está pagada."""
    if habitacion.estado == 'Ocupada' and nuevo_estado != 'Ocupada':
        actual = reserva_actual(habitacion)
        if actual and actual.pagado:
            actual.estado = 'completada'
    habitacion.estado = nuevo_estado


def empleado_de(usuario):
    """Ficha de empleado del usuario. Sus ids no coinciden con los de User."""
    return Empleado.query.filter_by(user_id=usuario.id).first()


def registrar_consumo(reserva, producto, monto, usuario):
    """Añade un consumo y lo suma al total de la reserva (sin commit)."""
    if reserva.estado in ESTADOS_CERRADOS:
        raise ReservaError('La reserva ya está cerrada y no admite consumos.')
    producto = (producto or '').strip()
    if not producto:
        raise ReservaError('Indique el producto o servicio.')
    try:
        valor = Decimal(str(monto).strip())
    except InvalidOperation:
        raise ReservaError('Por favor, ingresa un valor numérico válido para el monto.')
    if not valor.is_finite() or valor <= 0 or valor >= Decimal('10000000000'):
        raise ReservaError('El monto debe ser un número mayor a cero.')

    empleado = empleado_de(usuario)
    consumo = ConsumoPOS(
        reservacion_id=reserva.id,
        producto=producto[:100],
        monto=valor,
        empleado_id=empleado.id if empleado else None,
    )
    db.session.add(consumo)
    reserva.total_pago = Decimal(str(reserva.total_pago or 0)) + valor
    if reserva.facturas:
        # Ya se había facturado: el consumo nuevo vuelve a quedar por cobrar.
        reserva.pagado = False
    return consumo
