from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_user, logout_user, current_user
from app.models import User, Habitacion, Reservacion, ConfigHotel
from app.services.email_service import EmailService
from app.services.reservas_service import buscar_conflicto, cancelar_reserva
from app.helpers.security import SecurityManager
from app import db
from datetime import datetime, timedelta

cliente_bp = Blueprint('cliente', __name__)

ALLOWED_UPLOAD_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'pdf'}

@cliente_bp.route('/')
def home():
    return render_template('cliente/welcome.html')

@cliente_bp.route('/habitaciones', methods=['GET', 'POST'])
def habitaciones():
    habitaciones = Habitacion.query.all()
    
    if request.method == 'POST':
        habitacion_id = request.form.get('habitacion_id')
        fecha_inicio_str = request.form.get('fecha_inicio')
        fecha_fin_str = request.form.get('fecha_fin')
        
        habitacion = Habitacion.query.get_or_404(habitacion_id)
        
        try:
            fecha_inicio = datetime.strptime(fecha_inicio_str, '%Y-%m-%d')
            fecha_fin = datetime.strptime(fecha_fin_str, '%Y-%m-%d')
        except (ValueError, TypeError):
            flash('Fechas inválidas.', 'danger')
            return redirect(url_for('cliente.habitaciones'))
        
        if fecha_inicio >= fecha_fin:
            flash('La fecha de inicio debe ser anterior a la fecha de fin.', 'danger')
            return redirect(url_for('cliente.habitaciones'))
        
        if fecha_inicio.date() < datetime.now().date():
            flash('La fecha de inicio no puede ser anterior a hoy.', 'danger')
            return redirect(url_for('cliente.habitaciones'))
        
        # 1. Validar Límites Diarios (Máximo 20 por IP o Email)
        email = request.form.get('email', '').strip()
        if current_user.is_authenticated:
            email = current_user.email
        
        # Detrás de un proxy, remote_addr es la misma para todos los huéspedes.
        ip_addr = SecurityManager.get_client_ip()
        hace_24h = datetime.now() - timedelta(days=1)
        
        mismo_origen = Reservacion.ip_address == ip_addr
        if email:
            mismo_origen = mismo_origen | (Reservacion.email_cliente == email)
        conteo_reservas = Reservacion.query.filter(
            mismo_origen,
            Reservacion.fecha_creacion >= hace_24h
        ).count()
        
        if conteo_reservas >= 20:
            flash('Has alcanzado el límite máximo de 20 reservas por día. Inténtalo de nuevo mañana.', 'warning')
            return redirect(url_for('cliente.habitaciones'))
        
        # 2. Verificar Disponibilidad
        en_mantenimiento = habitacion.estado == 'Mantenimiento' and fecha_inicio.date() == datetime.now().date()
        if en_mantenimiento or buscar_conflicto(habitacion.id, fecha_inicio.date(), fecha_fin.date()):
            flash('La habitación no está disponible en las fechas seleccionadas.', 'danger')
            return redirect(url_for('cliente.habitaciones'))
        
        # 3. Crear Reserva en estado 'pendiente_pago'
        reserva = Reservacion(
            habitacion_id=habitacion.id,
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin,
            estado='pendiente_pago',
            codigo=Reservacion.generar_codigo(),
            ip_address=ip_addr
        )
        
        # Calcular Total
        noches = (fecha_fin - fecha_inicio).days
        reserva.total_pago = noches * habitacion.precio_noche
        
        if current_user.is_authenticated:
            reserva.usuario_id = current_user.id
            reserva.nombre_cliente = current_user.nombre
            reserva.email_cliente = current_user.email
            reserva.telefono_cliente = current_user.telefono
        else:
            nombre = request.form.get('nombre', '').strip()
            telefono = request.form.get('telefono', '').strip()
            
            if not nombre or not email or not telefono:
                flash('Debe completar todos los datos personales.', 'danger')
                return redirect(url_for('cliente.habitaciones'))
            
            reserva.nombre_cliente = nombre
            reserva.email_cliente = email
            reserva.telefono_cliente = telefono
        
        db.session.add(reserva)
        db.session.commit()
        
        return redirect(url_for('cliente.pago', reserva_id=reserva.id))
    
    return render_template('cliente/home.html', habitaciones=habitaciones)

@cliente_bp.route('/pago/<int:reserva_id>')
def pago(reserva_id):
    reserva = Reservacion.query.get_or_404(reserva_id)
    if reserva.estado != 'pendiente_pago':
        return redirect(url_for('cliente.home'))
    
    habitacion = Habitacion.query.get(reserva.habitacion_id)
    config = ConfigHotel.query.first()
    noches = (reserva.fecha_fin - reserva.fecha_inicio).days
    
    return render_template('cliente/pago.html', reserva=reserva, habitacion=habitacion, noches=noches, config=config)

@cliente_bp.route('/procesar_pago/<int:reserva_id>', methods=['POST'])
def procesar_pago(reserva_id):
    import os
    from werkzeug.utils import secure_filename
    
    reserva = Reservacion.query.get_or_404(reserva_id)
    if reserva.estado != 'pendiente_pago':
        return redirect(url_for('cliente.home'))
    
    metodo = request.form.get('metodo_pago', 'efectivo')
    if metodo not in ('nequi', 'efectivo'):
        # Cualquier otro valor marcaba la reserva como pagada sin haber pagado.
        flash('Seleccione un método de pago válido.', 'danger')
        return redirect(url_for('cliente.pago', reserva_id=reserva.id))
    
    # Otro huésped pudo confirmar las mismas fechas mientras esta esperaba el pago.
    if buscar_conflicto(reserva.habitacion_id, reserva.fecha_inicio.date(), reserva.fecha_fin.date(), excluir_id=reserva.id):
        reserva.estado = 'cancelada'
        db.session.commit()
        flash('La habitación acaba de ser reservada por otro huésped en esas fechas. No realice el pago y elija otra habitación.', 'danger')
        return redirect(url_for('cliente.habitaciones'))
    
    reserva.metodo_pago = metodo
    config = ConfigHotel.query.first()
    habitacion = db.session.get(Habitacion, reserva.habitacion_id)

    if metodo == 'nequi':
        file = request.files.get('comprobante')
        if file and file.filename:
            ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
            if ext not in ALLOWED_UPLOAD_EXTENSIONS:
                flash('El comprobante debe ser una imagen (PNG, JPG, WEBP) o PDF.', 'danger')
                return redirect(url_for('cliente.pago', reserva_id=reserva.id))
            uploads_dir = os.path.join(os.path.dirname(__file__), '..', 'static', 'uploads', 'comprobantes')
            os.makedirs(uploads_dir, exist_ok=True)
            filename = secure_filename(f"nequi_{reserva.codigo}_{file.filename}")
            file.save(os.path.join(uploads_dir, filename))
            reserva.comprobante_pago = filename

        reserva.estado = 'pendiente_verificacion'
        reserva.pagado = False
        db.session.commit()

        # El correo nunca debe romper la reserva: se registra su estado aparte.
        EmailService.enviar_confirmacion_reserva(reserva, habitacion, config)
        db.session.refresh(reserva)
        if reserva.email_estado == 'fallido':
            flash('Su reserva quedó registrada, pero el correo de confirmación no pudo enviarse. El personal le contactará manualmente.', 'warning')
        flash(f'¡Comprobante de Nequi recibido! Su reserva {reserva.codigo} ha quedado en estado "Nequi - pendiente de verificación" a la espera de validación por parte del personal de recepción.', 'info')
        return redirect(url_for('cliente.home'))

    elif metodo == 'efectivo':
        reserva.estado = 'activa'
        reserva.pagado = False

        if reserva.fecha_inicio.date() <= datetime.now().date():
            if habitacion and habitacion.estado == 'Disponible':
                habitacion.estado = 'Ocupada'

        db.session.commit()
        EmailService.enviar_confirmacion_reserva(reserva, habitacion, config)
        db.session.refresh(reserva)
        if reserva.email_estado == 'fallido':
            flash('Su reserva quedó confirmada, pero el correo no pudo enviarse. Guarde su código y el personal le contactará.', 'warning')
        flash(f'¡Reserva confirmada! Su código es {reserva.codigo}. El pago en efectivo se realizará al momento del Check-in.', 'success')
        return redirect(url_for('cliente.home'))


@cliente_bp.route('/login', methods=['GET', 'POST'])
def cliente_login():
    if current_user.is_authenticated and getattr(current_user, 'rol', None) == 'cliente':
        return redirect(url_for('cliente.mis_reservas'))
        
    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        
        rate_key = f"cliente_login_{SecurityManager.get_client_ip()}"
        bloqueado, segundos, _ = SecurityManager.check_rate_limit(rate_key)
        if bloqueado:
            flash(f'Demasiados intentos fallidos. Intente de nuevo en {segundos // 60 + 1} minutos.', 'danger')
            return render_template('cliente/login.html')
        
        user = User.query.filter(db.func.lower(User.email) == email.lower(), User.rol == 'cliente').first()
        
        if user and user.activo and user.check_password(password):
            login_user(user)
            SecurityManager.reset_attempts(rate_key)
            flash('¡Bienvenido de nuevo!', 'success')
            return redirect(url_for('cliente.mis_reservas'))
        else:
            SecurityManager.record_failed_attempt(rate_key)
            flash('Credenciales incorrectas. Por favor, intente de nuevo.', 'danger')
            
    return render_template('cliente/login.html')

@cliente_bp.route('/registro', methods=['GET', 'POST'])
def cliente_registro():
    if current_user.is_authenticated and getattr(current_user, 'rol', None) == 'cliente':
        return redirect(url_for('cliente.mis_reservas'))
        
    if request.method == 'POST':
        nombre = request.form.get('nombre', '').strip()
        email = request.form.get('email', '').strip()
        telefono = request.form.get('telefono', '').strip()
        password = request.form.get('password', '')
        password_confirm = request.form.get('password_confirm', '')
        
        if not all([nombre, email, telefono, password]):
            flash('Todos los campos son obligatorios.', 'danger')
        elif password != password_confirm:
            flash('Las contraseñas no coinciden.', 'danger')
        elif len(password) < 8:
            flash('La contraseña debe tener al menos 8 caracteres.', 'danger')
        elif len(email) > 80:
            flash('El correo electrónico es demasiado largo.', 'danger')
        elif User.query.filter(
            (db.func.lower(User.email) == email.lower()) | (db.func.lower(User.username) == email.lower())
        ).first():
            flash('Este correo electrónico ya está registrado.', 'danger')
        else:
            new_user = User(
                username=email,
                email=email,
                nombre=nombre,
                telefono=telefono,
                rol='cliente',
                activo=True
            )
            new_user.password = password
            db.session.add(new_user)
            db.session.commit()
            
            login_user(new_user)
            flash('Registro exitoso. ¡Bienvenido!', 'success')
            return redirect(url_for('cliente.mis_reservas'))
            
    return render_template('cliente/registro.html')

@cliente_bp.route('/logout_cliente')
def cliente_logout():
    if current_user.is_authenticated and getattr(current_user, 'rol', None) == 'cliente':
        logout_user()
        flash('Sesión cerrada exitosamente.', 'info')
    return redirect(url_for('cliente.home'))

@cliente_bp.route('/cancelar_codigo', methods=['GET', 'POST'])
def cancelar_codigo():
    if request.method == 'POST':
        codigo = request.form.get('codigo', '').strip().upper()
        reserva = Reservacion.query.filter(
            db.func.upper(Reservacion.codigo) == codigo,
            Reservacion.estado.in_(['activa', 'pendiente_pago'])
        ).first()
        
        if not reserva:
            flash('Código de reserva no encontrado o ya fue cancelado.', 'danger')
            return redirect(url_for('cliente.cancelar_codigo'))
        
        cancelar_reserva(reserva)
        db.session.commit()
        
        habitacion = Habitacion.query.get(reserva.habitacion_id)
        config = ConfigHotel.query.first()
        EmailService.enviar_cancelacion_reserva(reserva, habitacion, config)
        
        flash(f'La reserva {reserva.codigo} ha sido cancelada exitosamente.', 'success')
        return redirect(url_for('cliente.home'))
    
    return render_template('cliente/cancelar.html')

@cliente_bp.route('/mis_reservas')
def mis_reservas():
    if not current_user.is_authenticated or getattr(current_user, 'rol', None) != 'cliente':
        flash('Por favor, inicie sesión para ver sus reservas.', 'warning')
        return redirect(url_for('cliente.cliente_login'))
        
    reservas = Reservacion.query.filter_by(usuario_id=current_user.id).order_by(Reservacion.fecha_creacion.desc()).all()
    return render_template('cliente/reservas.html', reservas=reservas)

@cliente_bp.route('/cancelar/<int:reserva_id>', methods=['POST'])
def cancelar(reserva_id):
    if not current_user.is_authenticated or getattr(current_user, 'rol', None) != 'cliente':
        flash('Acceso no autorizado.', 'danger')
        return redirect(url_for('cliente.cliente_login'))
        
    reserva = Reservacion.query.get_or_404(reserva_id)
    
    if reserva.usuario_id != current_user.id:
        flash('No tiene permiso para cancelar esta reserva.', 'danger')
        return redirect(url_for('cliente.mis_reservas'))
    
    if reserva.estado not in ('activa', 'pendiente_pago'):
        flash('Esta reserva ya no se puede cancelar en línea.', 'warning')
        return redirect(url_for('cliente.mis_reservas'))
    
    cancelar_reserva(reserva)
    db.session.commit()
    
    habitacion = Habitacion.query.get(reserva.habitacion_id)
    config = ConfigHotel.query.first()
    EmailService.enviar_cancelacion_reserva(reserva, habitacion, config)
    
    flash('Reserva cancelada exitosamente.', 'success')
    return redirect(url_for('cliente.mis_reservas'))

