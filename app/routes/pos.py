from flask import Blueprint, render_template, request, redirect, url_for, flash
from app.models import Habitacion, Reservacion, ConsumoPOS
from app import db
from flask_login import current_user
from app.helpers.rbac import empleado_required
from app.services.reservas_service import ReservaError, registrar_consumo, reserva_actual

pos_bp = Blueprint('pos', __name__)

@pos_bp.route('/caja')
@empleado_required
def caja_principal():
    habitaciones_ocupadas = Habitacion.query.filter_by(estado='Ocupada').all()
    
    reservas_activas = []
    for hab in habitaciones_ocupadas:
        reserva = reserva_actual(hab)
        if reserva:
            reservas_activas.append({
                'habitacion': hab,
                'reserva_id': reserva.id
            })
    
    return render_template('pos/caja.html', activas=reservas_activas)

@pos_bp.route('/cargar_consumo/<int:reserva_id>', methods=['GET', 'POST'])
@empleado_required
def cargar_consumo(reserva_id):
    reserva = Reservacion.query.get_or_404(reserva_id)
    habitacion = Habitacion.query.get(reserva.habitacion_id)
    
    if request.method == 'POST':
        sin_factura = reserva.pagado and not reserva.facturas
        try:
            consumo = registrar_consumo(
                reserva, request.form.get('producto'), request.form.get('monto', ''), current_user
            )
            db.session.commit()

            flash(f'Cargo de ${consumo.monto:,.0f} por "{consumo.producto}" añadido exitosamente a la Habitación {habitacion.numero}.', 'success')
            if sin_factura:
                flash('La estancia ya figuraba como pagada: cobre este cargo aparte antes de facturar.', 'warning')
            return redirect(url_for('pos.caja_principal'))

        except ReservaError as e:
            db.session.rollback()
            flash(str(e), 'warning')
            return redirect(url_for('pos.cargar_consumo', reserva_id=reserva.id))
        except Exception as e:
            db.session.rollback()
            print(f"[ERROR] Error al registrar consumo: {e}")
            flash(f'Ocurrió un error al procesar el cargo: {str(e)}', 'danger')

    historial_consumos = ConsumoPOS.query.filter_by(reservacion_id=reserva.id).order_by(ConsumoPOS.fecha.desc()).all()

    return render_template(
        'pos/cargar_consumo.html', 
        reserva=reserva, 
        habitacion=habitacion,
        historial=historial_consumos,
        current_user_id=current_user.id,
        current_user_nombre=current_user.nombre
    )