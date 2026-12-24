from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from app.models import Habitacion, Reservacion, ConsumoPOS, Factura, ConfigHotel, ClienteFactura
from app import db
from datetime import datetime, timedelta
from flask_login import current_user
from app.helpers.rbac import admin_required, empleado_required
from app.services.facturacion_service import FacturacionService
from app.services.reservas_service import ESTADOS_ESTANCIA

reportes_bp = Blueprint('reportes', __name__)

# Reservas que nunca llegaron a confirmarse: no cuentan como ingreso.
ESTADOS_SIN_INGRESO = ('cancelada', 'pendiente_pago')


def leer_fecha(valor):
    """Convierte AAAA-MM-DD en datetime; None si falta o no es válida."""
    try:
        return datetime.strptime(valor or '', '%Y-%m-%d')
    except ValueError:
        return None



@reportes_bp.route('/historial')
@empleado_required
def historial():
    fecha_inicio = request.args.get('fecha_inicio')
    fecha_fin = request.args.get('fecha_fin')
    habitacion_id = request.args.get('habitacion_id')
    desde = leer_fecha(fecha_inicio)
    hasta = leer_fecha(fecha_fin)
    
    query = Reservacion.query
    
    if desde:
        query = query.filter(Reservacion.fecha_creacion >= desde)
    if hasta:
        query = query.filter(Reservacion.fecha_creacion < hasta + timedelta(days=1))
    if habitacion_id and habitacion_id.isdigit():
        query = query.filter(Reservacion.habitacion_id == int(habitacion_id))
    
    reservas = query.order_by(Reservacion.fecha_creacion.desc()).all()
    
    habitaciones = Habitacion.query.all()
    
    total_ingresos = sum(r.total_pago or 0 for r in reservas if r.estado not in ESTADOS_SIN_INGRESO)
    
    return render_template('reportes/historial.html', 
                         reservas=reservas, 
                         habitaciones=habitaciones,
                         total_ingresos=total_ingresos,
                         fecha_inicio=fecha_inicio,
                         fecha_fin=fecha_fin,
                         habitacion_id=habitacion_id)

@reportes_bp.route('/resumen_diario')
@admin_required
def resumen_diario():
    fecha_dt = leer_fecha(request.args.get('fecha')) or datetime.combine(datetime.now().date(), datetime.min.time())
    fecha = fecha_dt.strftime('%Y-%m-%d')
    
    reservas = Reservacion.query.filter(
        Reservacion.fecha_creacion >= fecha_dt,
        Reservacion.fecha_creacion < fecha_dt + timedelta(days=1),
        Reservacion.estado.notin_(ESTADOS_SIN_INGRESO)
    ).all()
    
    # total_pago ya incluye los consumos: aquí va solo el alojamiento.
    ingresos_noches = sum(r.costo_alojamiento for r in reservas)
    
    consumos = ConsumoPOS.query.join(Reservacion).filter(
        ConsumoPOS.fecha >= fecha_dt,
        ConsumoPOS.fecha < fecha_dt + timedelta(days=1),
        Reservacion.estado != 'cancelada'
    ).all()
    
    ingresos_pos = sum(c.monto for c in consumos)
    
    habitaciones = Habitacion.query.all()
    
    detalle_habitaciones = []
    for hab in habitaciones:
        reservas_hab = [r for r in reservas if r.habitacion_id == hab.id]
        consumos_hab = [c for c in consumos if c.reservacion.habitacion_id == hab.id]
        total_hab = sum(r.costo_alojamiento for r in reservas_hab) + sum(c.monto for c in consumos_hab)
        if total_hab > 0:
            detalle_habitaciones.append({
                'habitacion': hab,
                'reservas': reservas_hab,
                'consumos': consumos_hab,
                'total': total_hab
            })
    
    total_dia = ingresos_noches + ingresos_pos
    
    return render_template('reportes/resumen_diario.html',
                         fecha=fecha,
                         reservas=reservas,
                         consumos=consumos,
                         ingresos_noches=ingresos_noches,
                         ingresos_pos=ingresos_pos,
                         total_dia=total_dia,
                         detalle_habitaciones=detalle_habitaciones)

@reportes_bp.route('/facturacion')
@empleado_required
def facturacion():
    reservacion_id = request.args.get('reservacion_id')
    reservas_activas = [
        r for r in Reservacion.query.filter(Reservacion.estado.in_(ESTADOS_ESTANCIA)).all()
        if r.saldo_pendiente > 0
    ]
    
    config = ConfigHotel.query.first()
    if not config:
        config = ConfigHotel()
        db.session.add(config)
        db.session.commit()
    
    if reservacion_id:
        reserva = Reservacion.query.get_or_404(reservacion_id)
        habitacion = Habitacion.query.get(reserva.habitacion_id)
        consumos = ConsumoPOS.query.filter_by(reservacion_id=reserva.id).all()
        
        total_extras = sum(c.monto for c in consumos)
        costo_noches = reserva.costo_alojamiento
        
        return render_template('reportes/factura_imprimir.html',
                             reserva=reserva,
                             habitacion=habitacion,
                             consumos=consumos,
                             costo_noches=costo_noches,
                             total_extras=total_extras,
                             total=reserva.total_pago,
                             config=config,
                             factura=None)
    
    return render_template('reportes/facturacion.html', reservas_activas=reservas_activas)

@reportes_bp.route('/generar_factura', methods=['POST'])
@empleado_required
def generar_factura():
    reserva = Reservacion.query.get_or_404(request.form.get('reservacion_id', type=int) or 0)
    enviar_email = request.form.get('enviar_email', 'no') == 'si'
    try:
        if reserva.estado not in ESTADOS_ESTANCIA:
            raise ValueError(f'La reserva {reserva.codigo} no se puede facturar (estado: {reserva.estado}).')
        factura = FacturacionService.facturar(
            reserva,
            metodo_pago=request.form.get('metodo_pago'),
            direccion=request.form.get('direccion_cliente', ''),
        )
        if reserva.habitacion.estado == 'Ocupada':
            reserva.estado = 'facturada'
        db.session.commit()
        flash(f'Factura {factura.numero_factura} generada exitosamente.', 'success')
        if enviar_email and not FacturacionService.enviar(factura):
            flash('La factura no se pudo enviar por correo.', 'warning')
    except ValueError as e:
        db.session.rollback()
        flash(str(e), 'warning')
    
    # La lista de reportes es solo para administradores.
    if current_user.rol == 'admin':
        return redirect(url_for('reportes.lista_facturas'))
    return redirect(url_for('empleado.lista_facturas'))

@reportes_bp.route('/factura_gen/<int:reservacion_id>')
@empleado_required
def generar_factura_get(reservacion_id):
    reserva = Reservacion.query.get_or_404(reservacion_id)
    habitacion = reserva.habitacion
    config = ConfigHotel.query.first() or ConfigHotel()
    consumos = ConsumoPOS.query.filter_by(reservacion_id=reserva.id).all()
    costo_noches = reserva.costo_alojamiento
    return render_template('reportes/factura_generar.html', 
                        reserva=reserva, habitacion=habitacion, config=config,
                        consumos=consumos, costo_noches=costo_noches)

@reportes_bp.route('/config_hotel', methods=['GET', 'POST'])
@admin_required
def config_hotel():
    config = ConfigHotel.query.first()
    if not config:
        config = ConfigHotel()
        db.session.add(config)
        db.session.commit()
    
    if request.method == 'POST':
        for campo in ('nit', 'nombre', 'direccion', 'ciudad', 'telefono', 'email', 'web', 'nequi_numero'):
            if campo in request.form:
                setattr(config, campo, request.form.get(campo).strip())
        db.session.commit()
        flash('Configuración del hotel actualizada.', 'success')
        return redirect(url_for('reportes.config_hotel'))
    
    return render_template('reportes/config_hotel.html', config=config)

@reportes_bp.route('/imprimir_factura/<int:factura_id>')
@empleado_required
def imprimir_factura(factura_id):
    factura = Factura.query.get_or_404(factura_id)
    reserva = factura.reservacion
    habitacion = reserva.habitacion
    consumos, total_extras, costo_noches = FacturacionService.detalle(factura)
    
    config = ConfigHotel.query.first()
    if not config:
        config = ConfigHotel()
        db.session.add(config)
        db.session.commit()
    
    return render_template('reportes/factura_imprimir.html',
                          reserva=reserva,
                          habitacion=habitacion,
                          consumos=consumos,
                          costo_noches=costo_noches,
                          total_extras=total_extras,
                          total=factura.total,
                          config=config,
                          factura=factura)

@reportes_bp.route('/facturas')
@admin_required
def lista_facturas():
    facturas = Factura.query.order_by(Factura.fecha_emision.desc()).all()
    return render_template('reportes/lista_facturas.html', facturas=facturas)

@reportes_bp.route('/facturas/reenviar/<int:factura_id>', methods=['POST'])
@admin_required
def reenviar_factura(factura_id):
    factura = Factura.query.get_or_404(factura_id)
    reserva = factura.reservacion
    
    if reserva and reserva.email_cliente:
        if FacturacionService.enviar(factura):
            flash(f'Factura enviada a {reserva.email_cliente}', 'success')
        else:
            flash('Error al enviar el correo. Verifique que el email sea válido.', 'danger')
    else:
        flash('La reserva no tiene email registrado.', 'warning')
    
    return redirect(url_for('reportes.lista_facturas'))

@reportes_bp.route('/clientes')
@admin_required
def lista_clientes():
    clientes = ClienteFactura.query.order_by(ClienteFactura.nombre).all()
    return render_template('reportes/clientes.html', clientes=clientes)

@reportes_bp.route('/clientes/guardar', methods=['POST'])
@admin_required
def guardar_cliente():
    nit = request.form.get('nit', '').strip()
    nombre = request.form.get('nombre', '').strip()
    tipo_documento = request.form.get('tipo_documento', 'nit')
    direccion = request.form.get('direccion', '').strip()
    email = request.form.get('email', '').strip()
    telefono = request.form.get('telefono', '').strip()
    
    if not nit or not nombre:
        flash('NIT y nombre son obligatorios.', 'danger')
        return redirect(url_for('reportes.lista_clientes'))
    
    # Check if exists
    cliente_existente = ClienteFactura.query.filter_by(nit=nit).first()
    if cliente_existente:
        cliente_existente.nombre = nombre
        cliente_existente.tipo_documento = tipo_documento
        cliente_existente.direccion = direccion
        cliente_existente.email = email
        cliente_existente.telefono = telefono
        flash(f'Cliente {nombre} actualizado.', 'success')
    else:
        nuevo_cliente = ClienteFactura(
            nit=nit,
            nombre=nombre,
            tipo_documento=tipo_documento,
            direccion=direccion,
            email=email,
            telefono=telefono
        )
        db.session.add(nuevo_cliente)
        flash(f'Cliente {nombre} registrado.', 'success')
    
    db.session.commit()
    return redirect(url_for('reportes.lista_clientes'))

@reportes_bp.route('/clientes/buscar/<nit>')
@empleado_required
def buscar_cliente(nit):
    cliente = ClienteFactura.query.filter_by(nit=nit).first()
    if cliente:
        return jsonify({
            'encontrado': True,
            'nit': cliente.nit,
            'nombre': cliente.nombre,
            'tipo_documento': cliente.tipo_documento,
            'direccion': cliente.direccion or '',
            'email': cliente.email or '',
            'telefono': cliente.telefono or ''
        })
    return jsonify({'encontrado': False})