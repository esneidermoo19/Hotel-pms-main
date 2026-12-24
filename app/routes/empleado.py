"""
Panel de Empleado - Blueprint con RBAC
Acceso: Solo empleados (NO admins)
Funciones: Reservas, Facturación, Consumos, Clientes
"""
from flask import Blueprint, render_template, request, redirect, url_for, flash
from app.models import Habitacion, Reservacion, Factura, ClienteFactura, ConfigHotel
from app import db
from datetime import datetime, timedelta
import json
from flask_login import login_required, current_user
from app.helpers.rbac import empleado_required
from app.services import reservas_service as reservas_svc
from app.services.email_service import EmailService
from app.services.facturacion_service import FacturacionService
from app.services.turnos_service import abrir_turno, cerrar_turno, turno_abierto

empleado_bp = Blueprint('empleado', __name__, url_prefix='/empleado')


@empleado_bp.route('/')
def index():
    """Redirige al dashboard de recepción"""
    if not current_user.is_authenticated:
        return redirect(url_for('staff.login'))
    
    return redirect(url_for('recep.dashboard'))


@empleado_bp.route('/dashboard')
@login_required
@empleado_required
def dashboard():
    """Dashboard del empleado"""
    inicio_hoy = datetime.combine(datetime.now().date(), datetime.min.time())
    fin_hoy = inicio_hoy + timedelta(days=1)
    
    libres = Habitacion.query.filter_by(estado='Disponible').count()
    ocupadas = Habitacion.query.filter_by(estado='Ocupada').count()
    
    # Check-ins hoy
    checkins_hoy = Reservacion.query.filter(
        Reservacion.fecha_inicio >= inicio_hoy,
        Reservacion.fecha_inicio < fin_hoy,
        Reservacion.estado == 'activa'
    ).count()
    
    # Check-outs hoy
    checkouts_hoy = Reservacion.query.filter(
        Reservacion.fecha_fin >= inicio_hoy,
        Reservacion.fecha_fin < fin_hoy,
        Reservacion.estado.in_(['checkin', 'facturada'])
    ).count()
    
    pendientes_pago = 0
    for hab in Habitacion.query.filter_by(estado='Ocupada').all():
        reserva = reservas_svc.reserva_actual(hab)
        if reserva and not reserva.pagado:
            pendientes_pago += 1
    
    # Obtener datos de horario del empleado
    hora_entrada = None
    hora_salida = None
    horas_trabajadas = None
    
    empleado = reservas_svc.empleado_de(current_user)
    if empleado:
        hora_entrada = empleado.hora_entrada
        hora_salida = empleado.hora_salida
        horas_trabajadas = empleado.horas_trabajadas()
    
    return render_template('empleado/dashboard.html',
                         libres=libres,
                         ocupadas=ocupadas,
                         checkins_hoy=checkins_hoy,
                         checkouts_hoy=checkouts_hoy,
                         pendientes=pendientes_pago,
                         hora_entrada=hora_entrada,
                         hora_salida=hora_salida,
                         horas_trabajadas=horas_trabajadas)


@empleado_bp.route('/registrar_entrada', methods=['POST'])
@login_required
@empleado_required
def registrar_entrada():
    """Registrar hora de entrada"""
    empleado = reservas_svc.empleado_de(current_user)
    if empleado:
        _, creado = abrir_turno(empleado)
        db.session.commit()
        if creado:
            flash('Entrada registrada. ¡Buen turno!', 'success')
        else:
            flash('Ya tienes un turno activo en este momento.', 'warning')
    return redirect(url_for('empleado.dashboard'))


@empleado_bp.route('/registrar_salida', methods=['POST'])
@login_required
@empleado_required
def registrar_salida():
    """Registrar hora de salida"""
    empleado = reservas_svc.empleado_de(current_user)
    if empleado:
        turno = turno_abierto(empleado.id)
        if turno:
            cerrar_turno(turno)
            db.session.commit()
            flash('Salida registrada. ¡Hasta mañana!', 'success')
        else:
            flash('No tienes ningún turno activo para finalizar.', 'warning')
    return redirect(url_for('empleado.dashboard'))


@empleado_bp.route('/logout')
@login_required
@empleado_required
def logout():
    """Cerrar sesión"""
    return redirect(url_for('staff.logout'))


# ============================================
# RECEPCIÓN - Reservar habitaciones
# ============================================

@empleado_bp.route('/recepcion')
@login_required
@empleado_required
def recepcion():
    """Panel de recepción"""
    habitaciones_libres = Habitacion.query.filter_by(estado='Disponible').order_by(Habitacion.numero).all()
    habitaciones_mantenimiento = Habitacion.query.filter_by(estado='Mantenimiento').order_by(Habitacion.numero).all()
    habitaciones_ocupadas = Habitacion.query.filter_by(estado='Ocupada').all()
    
    pendientes = []
    pagadas = []
    
    for hab in habitaciones_ocupadas:
        reserva = reservas_svc.reserva_actual(hab)
        item = {'habitacion': hab, 'reserva': reserva}
        if reserva and not reserva.pagado:
            pendientes.append(item)
        else:
            pagadas.append(item)
    
    return render_template('empleado/recepcion.html',
                         libres=habitaciones_libres,
                         mantenimiento=habitaciones_mantenimiento,
                         pendientes=pendientes,
                         pagadas=pagadas)


@empleado_bp.route('/reserva/nueva/<int:habitacion_id>', methods=['GET', 'POST'])
@login_required
@empleado_required
def nueva_reserva(habitacion_id):
    """Crear nueva reserva"""
    habitacion = Habitacion.query.get_or_404(habitacion_id)
    
    if habitacion.estado == 'Mantenimiento':
        flash('Esta habitación está bajo mantenimiento y no puede reservarse por ahora.', 'warning')
        return redirect(url_for('empleado.recepcion'))
    
    if request.method == 'POST':
        nombre = request.form.get('nombre', '').strip()
        telefono = request.form.get('telefono', '').strip()
        email_cliente = request.form.get('email_huesped', '').strip()
        fecha_inicio = request.form.get('fecha_ingreso', '')
        fecha_fin = request.form.get('fecha_salida', '')
        tipo_doc = request.form.get('tipo_documento', 'cedula')
        cedula = request.form.get('cedula', '').strip()
        
        hay_menores = request.form.get('hay_menores', 'no') == 'si'
        cantidad_menores = min(request.form.get('cantidad_menores', 0, type=int), 10) if hay_menores else 0
        
        lista_menores = []
        if hay_menores:
            for i in range(1, cantidad_menores + 1):
                m_nombre = request.form.get(f'nombre_menor_{i}', '').strip()
                m_doc = request.form.get(f'doc_menor_{i}', '').strip()
                if m_nombre:
                    lista_menores.append({
                        'nombre': m_nombre,
                        'documento': m_doc
                    })
        
        try:
            fecha_in = datetime.strptime(fecha_inicio, '%Y-%m-%d').date()
            fecha_out = datetime.strptime(fecha_fin, '%Y-%m-%d').date()
            dias = (fecha_out - fecha_in).days
            
            if dias <= 0:
                flash('La fecha de salida debe ser mayor.', 'warning')
                return render_template('empleado/reserva_form.html', habitacion=habitacion, now=datetime.now())
            if not nombre or not telefono:
                flash('El nombre y el teléfono del huésped son obligatorios.', 'warning')
                return render_template('empleado/reserva_form.html', habitacion=habitacion, now=datetime.now())
            
            conflicto = reservas_svc.buscar_conflicto(habitacion.id, fecha_in, fecha_out)
            es_hoy = fecha_in <= datetime.now().date() < fecha_out
            if conflicto or (es_hoy and habitacion.estado == 'Ocupada'):
                flash('La habitación no está disponible en las fechas seleccionadas.', 'danger')
                return render_template('empleado/reserva_form.html', habitacion=habitacion, now=datetime.now())
            
            empleado = reservas_svc.empleado_de(current_user)
            datos_menores_json = ''
            if lista_menores:
                datos_menores_json = json.dumps(lista_menores)
            
            reserva = Reservacion(
                habitacion_id=habitacion_id,
                nombre_cliente=nombre,
                telefono_cliente=telefono,
                email_cliente=email_cliente,
                tipo_documento=tipo_doc,
                cedula_nit=cedula,
                fecha_inicio=datetime.combine(fecha_in, datetime.min.time()),
                fecha_fin=datetime.combine(fecha_out, datetime.min.time()),
                total_pago=dias * habitacion.precio_noche,
                estado='activa',
                menores=len(lista_menores),
                datos_menores=datos_menores_json if lista_menores else None,
                empleado_id=empleado.id if empleado else None,
                codigo=Reservacion.generar_codigo()
            )
            db.session.add(reserva)
            if es_hoy:
                habitacion.estado = 'Ocupada'
            db.session.commit()

            # Reserva creada por staff: intentar correo de confirmación (resiliente).
            try:
                _config = ConfigHotel.query.first()
                EmailService.enviar_confirmacion_reserva(reserva, habitacion, _config)
            except Exception:
                db.session.rollback()
            
            flash(f'Reserva creada para {nombre}. Liquidación se gestionará en Caja.', 'success')
            return redirect(url_for('empleado.recepcion'))
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'danger')
    
    return render_template('empleado/reserva_form.html', habitacion=habitacion, now=datetime.now())


@empleado_bp.route('/reserva/<int:reserva_id>/accion', methods=['POST'])
@login_required
@empleado_required
def accion_reserva(reserva_id):
    """Acciones: checkin, checkout, pagar"""
    reserva = Reservacion.query.get_or_404(reserva_id)
    accion = request.form.get('accion')
    
    habitacion = reserva.habitacion
    
    if accion == 'checkin':
        ocupante = reservas_svc.reserva_actual(habitacion) if habitacion.estado == 'Ocupada' else None
        if reserva.estado != 'activa' or (ocupante and ocupante.id != reserva.id):
            flash(f'La reserva {reserva.codigo} no admite check-in en este momento.', 'warning')
        else:
            reserva.estado = 'checkin'
            habitacion.estado = 'Ocupada'
            db.session.commit()
            flash(f'Check-in exitoso para {reserva.nombre_cliente}. ¡Bienvenidos!', 'success')

    elif accion == 'checkout':
        if reserva.estado not in reservas_svc.ESTADOS_ESTANCIA:
            flash(f'La reserva {reserva.codigo} no tiene una estancia activa.', 'warning')
        elif not reserva.pagado:
            # Cerrarla aquí la sacaría de Caja y la cuenta quedaría sin cobrar.
            flash(f'{reserva.nombre_cliente} tiene un saldo pendiente. Cobre la estancia en Caja antes del check-out.', 'warning')
        else:
            actual = reservas_svc.reserva_actual(habitacion)
            if actual and actual.id == reserva.id:
                habitacion.estado = 'Disponible'
            reserva.estado = 'completada'
            db.session.commit()
            flash(f'Check-out de {reserva.nombre_cliente} completado. La Habitación #{habitacion.numero} ahora está disponible.', 'success')

    elif accion == 'pagar':
        return cobrar_reserva(reserva_id)

    else:
        flash('Acción no válida.', 'danger')
    
    return redirect(url_for('empleado.recepcion'))


@empleado_bp.route('/habitacion/<int:habitacion_id>/mantenimiento', methods=['POST'])
@login_required
@empleado_required
def toggle_mantenimiento(habitacion_id):
    """Poner o quitar habitación de mantenimiento"""
    habitacion = Habitacion.query.get_or_404(habitacion_id)
    if habitacion.estado == 'Disponible':
        habitacion.estado = 'Mantenimiento'
        flash(f'Habitación {habitacion.numero} puesta en mantenimiento.', 'warning')
    elif habitacion.estado == 'Mantenimiento':
        habitacion.estado = 'Disponible'
        flash(f'Habitación {habitacion.numero} ahora está disponible.', 'success')
    else:
        flash('Solo se pueden poner en mantenimiento habitaciones que estén disponibles.', 'danger')
    
    db.session.commit()
    return redirect(url_for('empleado.recepcion'))

@empleado_bp.route('/habitacion/estado/<int:habitacion_id>', methods=['POST'])
@login_required
@empleado_required
def cambiar_estado_habitacion(habitacion_id):
    """Cambiar estado de habitación directamente"""
    habitacion = Habitacion.query.get_or_404(habitacion_id)
    nuevo_estado = request.form.get('estado')
    
    if nuevo_estado in ['Disponible', 'Ocupada', 'Mantenimiento']:
        reservas_svc.cambiar_estado_habitacion(habitacion, nuevo_estado)
        db.session.commit()
        flash(f'Habitación {habitacion.numero} actualizada a {nuevo_estado}.', 'success')
    else:
        flash('Estado no válido.', 'danger')
    
    return redirect(url_for('empleado.recepcion'))


# ============================================
# CONSUMOS - Agregar extras a habitaciones
# ============================================

@empleado_bp.route('/consumos')
@login_required
@empleado_required
def consumos():
    """Panel de consumos"""
    activas = []
    for hab in Habitacion.query.filter_by(estado='Ocupada').all():
        reserva = reservas_svc.reserva_actual(hab)
        if reserva:
            activas.append({
                'habitacion': hab,
                'reserva': reserva,
                'reserva_id': reserva.id
            })
    
    return render_template('empleado/consumos.html', activas=activas)


@empleado_bp.route('/consumo/agregar/<int:reserva_id>', methods=['POST'])
@login_required
@empleado_required
def agregar_consumo(reserva_id):
    """Agregar consumo extra"""
    reserva = Reservacion.query.get_or_404(reserva_id)
    try:
        consumo = reservas_svc.registrar_consumo(
            reserva, request.form.get('producto'), request.form.get('monto', ''), current_user
        )
        db.session.commit()
        flash(f'Consumo agregado: {consumo.producto} - ${consumo.monto:,.0f}', 'success')
    except reservas_svc.ReservaError as e:
        db.session.rollback()
        flash(str(e), 'warning')
    
    return redirect(url_for('empleado.consumos'))


# ============================================
# FACTURACIÓN - Generar facturas
# ============================================

@empleado_bp.route('/facturacion')
@login_required
@empleado_required
def facturacion():
    """Panel de facturación y cobros"""
    abiertas = Reservacion.query.filter(
        Reservacion.estado.in_(reservas_svc.ESTADOS_ESTANCIA)
    ).order_by(Reservacion.id.desc()).all()
    reservas_activas = [r for r in abiertas if r.saldo_pendiente > 0]
    
    inicio_hoy = datetime.combine(datetime.now().date(), datetime.min.time())
    total_hoy = db.session.query(db.func.sum(Factura.total)).filter(
        Factura.fecha_emision >= inicio_hoy,
        Factura.fecha_emision < inicio_hoy + timedelta(days=1)
    ).scalar() or 0
    
    return render_template('empleado/facturacion.html', reservas_activas=reservas_activas, total_hoy=total_hoy)


@empleado_bp.route('/cobrar/<int:reserva_id>', methods=['POST'])
@login_required
@empleado_required
def cobrar_reserva(reserva_id):
    """Cobrar una reserva y generar factura"""
    reserva = Reservacion.query.get_or_404(reserva_id)
    factura_electronica = request.form.get('factura_electronica') == 'si'
    imprimir = request.form.get('imprimir') == 'si'
    
    if reserva.estado not in reservas_svc.ESTADOS_ESTANCIA:
        flash(f'La reserva {reserva.codigo} no se puede cobrar (estado: {reserva.estado}).', 'warning')
        return redirect(url_for('empleado.facturacion'))
    
    try:
        factura = FacturacionService.facturar(reserva)
        # Una reserva futura pagada por adelantado sigue 'activa' para poder
        # hacerle el check-in cuando llegue el huésped.
        if reserva.habitacion.estado == 'Ocupada':
            actual = reservas_svc.reserva_actual(reserva.habitacion)
            if actual and actual.id == reserva.id:
                reserva.estado = 'facturada'
        db.session.commit()
    except ValueError as e:
        db.session.rollback()
        flash(str(e), 'warning')
        return redirect(url_for('empleado.facturacion'))
    
    mensaje = f'¡Gracias por su pago! Factura {factura.numero_factura} generada.'
    if factura_electronica:
        if FacturacionService.enviar(factura):
            mensaje = f'¡Gracias por su pago! Factura {factura.numero_factura} enviada al correo.'
        else:
            flash('La factura no se pudo enviar por correo. Puede reenviarla desde Facturas.', 'warning')
    flash(mensaje, 'success')
    
    if imprimir:
        return redirect(url_for('empleado.imprimir_factura', factura_id=factura.id))
    
    return redirect(url_for('empleado.facturacion'))


@empleado_bp.route('/factura/imprimir/<int:factura_id>')
@login_required
@empleado_required
def imprimir_factura(factura_id):
    """Mostrar factura para imprimir"""
    factura = Factura.query.get_or_404(factura_id)
    reserva = Reservacion.query.get(factura.reservacion_id)
    habitacion = Habitacion.query.get(reserva.habitacion_id) if reserva else None
    config = ConfigHotel.query.first()
    
    return render_template('empleado/factura_imprimir.html',
                         factura=factura, reserva=reserva, habitacion=habitacion, config=config)



@empleado_bp.route('/facturas')
@login_required
@empleado_required
def lista_facturas():
    """Lista de facturas"""
    buscar = request.args.get('buscar', '')
    query = Factura.query
    if buscar:
        query = query.filter(
            (Factura.numero_factura.ilike(f'%{buscar}%')) | 
            (Factura.nombre_cliente.ilike(f'%{buscar}%'))
    )
    facturas = query.order_by(Factura.fecha_emision.desc()).limit(100).all()
    return render_template('empleado/facturas.html', facturas=facturas, buscar=buscar)


@empleado_bp.route('/factura/enviar/<int:factura_id>', methods=['POST'])
@login_required
@empleado_required
def enviar_factura(factura_id):
    """Reenviar factura por correo"""
    factura = Factura.query.get_or_404(factura_id)
    reserva = Reservacion.query.get(factura.reservacion_id)
    
    if not reserva or not reserva.email_cliente:
        flash('La reserva no tiene email registrado', 'danger')
        return redirect(url_for('empleado.lista_facturas'))
    
    try:
        resultado = FacturacionService.enviar(factura)
        if resultado:
            flash(f'Factura reenviada a {reserva.email_cliente}', 'success')
        else:
            flash('No se pudo enviar el correo. Verifique la configuración SMTP.', 'danger')
    except Exception as e:
        flash(f'Error al enviar: {e}', 'danger')
    
    return redirect(url_for('empleado.lista_facturas'))


# ============================================
# CLIENTES - Gestión de clientes para facturación
# ============================================

@empleado_bp.route('/clientes')
@login_required
@empleado_required
def lista_clientes():
    """Lista de clientes"""
    buscar = request.args.get('buscar', '')
    query = ClienteFactura.query
    if buscar:
        query = query.filter(
            db.or_(
                ClienteFactura.nombre.ilike(f'%{buscar}%'),
                ClienteFactura.nit.ilike(f'%{buscar}%')
            )
        )
    clientes = query.order_by(ClienteFactura.nombre).limit(100).all()
    return render_template('empleado/clientes.html', clientes=clientes, buscar=buscar)


@empleado_bp.route('/cliente/nuevo', methods=['GET', 'POST'])
@login_required
@empleado_required
def nuevo_cliente():
    """Agregar cliente"""
    if request.method == 'POST':
        try:
            nit = request.form.get('nit', '').strip()
            nombre = request.form.get('nombre', '').strip()
            tipo_doc = request.form.get('tipo_documento', 'nit')
            direccion = request.form.get('direccion', '').strip()
            email = request.form.get('email', '').strip()
            telefono = request.form.get('telefono', '').strip()
            
            if not nit or not nombre:
                flash('NIT y Nombre son obligatorios.', 'warning')
                return render_template('empleado/cliente_form.html')
            
            existente = ClienteFactura.query.filter_by(nit=nit).first()
            if existente:
                flash('Ya existe un cliente con este NIT.', 'warning')
                return render_template('empleado/cliente_form.html')
            
            cliente = ClienteFactura(
                nit=nit,
                nombre=nombre,
                tipo_documento=tipo_doc,
                direccion=direccion,
                email=email,
                telefono=telefono
            )
            db.session.add(cliente)
            db.session.commit()
            flash(f'Cliente {nombre} agregado.', 'success')
            return redirect(url_for('empleado.lista_clientes'))
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'danger')
    
    return render_template('empleado/cliente_form.html')