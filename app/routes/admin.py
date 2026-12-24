from flask import Blueprint, render_template, request, redirect, url_for, flash
from app.models import (
    ConsumoPOS, Empleado, Factura, Habitacion, HorarioEmpleado, Reservacion, TurnoEmpleado, User
)
from app import db
from flask_login import current_user
from app.helpers.rbac import admin_required
from app.services.turnos_service import abrir_turno, cerrar_turno, turno_abierto
import os
import re
import secrets
from werkzeug.utils import secure_filename
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), '..', 'static', 'img', 'habitaciones')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def guardar_imagen_habitacion():
    """Guarda la imagen subida y devuelve su nombre, o None si no se envió."""
    file = request.files.get('imagen')
    if not file or not file.filename:
        return None
    if not allowed_file(file.filename):
        raise ValueError('La imagen debe ser PNG, JPG, GIF o WEBP.')
    # Prefijo único: dos fotos llamadas igual no deben sobrescribirse.
    nombre = f"{secrets.token_hex(4)}_{secure_filename(file.filename)}"
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    file.save(os.path.join(UPLOAD_FOLDER, nombre))
    return nombre


def datos_habitacion():
    """Valida el formulario de habitación y devuelve los campos del modelo."""
    numero = (request.form.get('numero') or '').strip()
    if not numero:
        raise ValueError('El número de habitación es obligatorio.')
    try:
        precio = Decimal(request.form.get('precio_noche') or '')
        camas = int(request.form.get('cantidad_camas') or 1)
        capacidad = int(request.form.get('capacidad_max') or 2)
    except (InvalidOperation, ValueError):
        raise ValueError('El precio, las camas y la capacidad deben ser números.')
    if not precio.is_finite() or precio <= 0:
        raise ValueError('El precio por noche debe ser mayor a cero.')
    if camas < 1 or capacidad < 1:
        raise ValueError('Las camas y la capacidad deben ser al menos 1.')
    datos = {
        'numero': numero,
        'tipo': request.form.get('tipo'),
        'precio_noche': precio,
        'descripcion': request.form.get('descripcion'),
        'cantidad_camas': camas,
        'tipo_camas': request.form.get('tipo_camas'),
        'capacidad_max': capacidad,
    }
    for campo in ('tiene_bano_privado', 'tiene_ventana', 'tiene_terraza', 'tiene_frigobar',
                  'tiene_aire', 'tiene_television', 'wifi'):
        datos[campo] = campo in request.form
    return datos


admin_bp = Blueprint('admin', __name__)


@admin_bp.route('/')
@admin_required
def dashboard():
    """Dashboard administrativo"""
    habitaciones = Habitacion.query.all()
    usuarios = User.query.all()
    hoy = datetime.now().date()
    
    # Todos los turnos de hoy
    turnos_hoy = []
    for turno in TurnoEmpleado.query.filter_by(fecha=hoy).order_by(TurnoEmpleado.hora_entrada.desc()).all():
        emp = db.session.get(Empleado, turno.empleado_id)
        if emp:
            horas = turno.horas if turno.horas else (turno.calcular_horas() if turno.hora_entrada else 0)
            entrada_str = turno.hora_entrada.strftime('%H:%M') if turno.hora_entrada else '-'
            salida_str = turno.hora_salida.strftime('%H:%M') if turno.hora_salida else 'En turno'
            
            turnos_hoy.append({
                'nombre': emp.nombre,
                'cargo': emp.cargo,
                'entrada': entrada_str,
                'salida': salida_str,
                'horas': horas,
                'estado': turno.estado
            })
    
    # Empleados actualmente en turno (sin salida)
    empleados_en_turno = []
    for emp in Empleado.query.all():
        if emp.user_id:
            tiene_turno_hoy = turno_abierto(emp.id)
            if tiene_turno_hoy:
                horas = tiene_turno_hoy.calcular_horas()
                empleados_en_turno.append({
                    'nombre': emp.nombre,
                    'cargo': emp.cargo,
                    'entrada': tiene_turno_hoy.hora_entrada.strftime('%H:%M') if tiene_turno_hoy.hora_entrada else '-',
                    'horas': horas,
                    'estado': 'En turno'
                })
    
    # Facturación e Ingresos de Hoy
    inicio_hoy = datetime.combine(hoy, datetime.min.time())
    total_ingresos_hoy = db.session.query(func.sum(Factura.total)).filter(
        Factura.fecha_emision >= inicio_hoy,
        Factura.fecha_emision < inicio_hoy + timedelta(days=1)
    ).scalar() or 0
    facturas_recientes = Factura.query.order_by(Factura.fecha_emision.desc()).limit(5).all()
    reservas_activas_count = Reservacion.query.filter(Reservacion.estado.in_(['activa', 'checkin'])).count()
    reservas_verificacion = Reservacion.query.filter_by(estado='pendiente_verificacion').order_by(Reservacion.fecha_creacion.desc()).all()
    
    return render_template('admin/dashboard.html', 
                         habitaciones=habitaciones,
                         usuarios=usuarios,
                         empleados_en_turno=empleados_en_turno,
                         turnos_hoy=turnos_hoy,
                         total_ingresos_hoy=total_ingresos_hoy,
                         facturas_recientes=facturas_recientes,
                         reservas_activas_count=reservas_activas_count,
                         reservas_verificacion=reservas_verificacion)

@admin_bp.route('/habitaciones')
@admin_required
def gestionar_habitaciones():
    habitaciones = Habitacion.query.order_by(Habitacion.numero).all()
    return render_template('admin/habitaciones.html', habitaciones=habitaciones)

@admin_bp.route('/habitaciones/nueva', methods=['GET', 'POST'])
@admin_required
def nueva_habitacion():
    if request.method == 'POST':
        try:
            habitacion = Habitacion(**datos_habitacion())
            habitacion.imagen = guardar_imagen_habitacion()
            db.session.add(habitacion)
            db.session.commit()
            flash('Habitación creada exitosamente.', 'success')
            return redirect(url_for('admin.gestionar_habitaciones'))
        except IntegrityError:
            db.session.rollback()
            flash('Ya existe una habitación con ese número.', 'danger')
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'danger')
    return render_template('admin/form_habitacion.html', habitacion=None)

@admin_bp.route('/habitaciones/editar/<int:id>', methods=['GET', 'POST'])
@admin_required
def editar_habitacion(id):
    habitacion = Habitacion.query.get_or_404(id)
    if request.method == 'POST':
        try:
            for campo, valor in datos_habitacion().items():
                setattr(habitacion, campo, valor)
            imagen = guardar_imagen_habitacion()
            if imagen:
                habitacion.imagen = imagen
            db.session.commit()
            flash('Habitación actualizada.', 'success')
            return redirect(url_for('admin.gestionar_habitaciones'))
        except IntegrityError:
            db.session.rollback()
            flash('Ya existe una habitación con ese número.', 'danger')
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'danger')
    return render_template('admin/form_habitacion.html', habitacion=habitacion)

@admin_bp.route('/habitaciones/eliminar/<int:id>', methods=['POST'])
@admin_required
def eliminar_habitacion(id):
    habitacion = Habitacion.query.get_or_404(id)
    if habitacion.estado == 'Ocupada':
        flash('No se puede eliminar una habitación ocupada.', 'warning')
        return redirect(url_for('admin.gestionar_habitaciones'))
    if Reservacion.query.filter_by(habitacion_id=habitacion.id).first():
        flash('No se puede eliminar: la habitación tiene reservas en el historial.', 'warning')
        return redirect(url_for('admin.gestionar_habitaciones'))
    try:
        db.session.delete(habitacion)
        db.session.commit()
        flash('Habitación eliminada.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error al eliminar: {str(e)}', 'danger')
    return redirect(url_for('admin.gestionar_habitaciones'))

@admin_bp.route('/usuarios')
@admin_required
def gestionar_usuarios():
    usuarios = User.query.order_by(User.nombre).all()
    return render_template('admin/usuarios.html', usuarios=usuarios)

@admin_bp.route('/usuarios/nuevo', methods=['GET', 'POST'])
@admin_required
def nuevo_usuario():
    if request.method == 'POST':
        try:
            username = (request.form.get('username') or '').strip()
            password = request.form.get('password') or ''
            if not username or len(password) < 4:
                flash('Indique un usuario y una clave de al menos 4 caracteres.', 'danger')
                return redirect(url_for('admin.nuevo_usuario'))
            # El login no distingue mayúsculas, así que la unicidad tampoco.
            if User.query.filter(func.lower(User.username) == username.lower()).first():
                flash('El usuario ya existe.', 'danger')
                return redirect(url_for('admin.nuevo_usuario'))
            
            usuario = User(
                username=username,
                password=password,
                nombre=request.form.get('nombre'),
                email=request.form.get('email'),
                telefono=request.form.get('telefono'),
                rol=request.form.get('rol')
            )
            db.session.add(usuario)
            db.session.commit()
            flash('Usuario creado exitosamente.', 'success')
            return redirect(url_for('admin.gestionar_usuarios'))
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'danger')
    return render_template('admin/form_usuario.html', usuario=None)

@admin_bp.route('/usuarios/editar/<int:id>', methods=['GET', 'POST'])
@admin_required
def editar_usuario(id):
    usuario = User.query.get_or_404(id)
    if request.method == 'POST':
        try:
            # Solo se tocan los campos enviados: el formulario no incluye
            # email ni teléfono y antes los borraba al guardar.
            for campo in ('nombre', 'email', 'telefono', 'rol'):
                if campo in request.form:
                    setattr(usuario, campo, request.form.get(campo))
            if usuario.id == current_user.id:
                usuario.rol = 'admin'
            if request.form.get('password'):
                usuario.password = request.form.get('password')
            db.session.commit()
            flash('Usuario actualizado.', 'success')
            return redirect(url_for('admin.gestionar_usuarios'))
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {str(e)}', 'danger')
    return render_template('admin/form_usuario.html', usuario=usuario)

@admin_bp.route('/usuarios/eliminar/<int:id>', methods=['POST'])
@admin_required
def eliminar_usuario(id):
    usuario = User.query.get_or_404(id)
    if usuario.id == current_user.id:
        flash('No puedes eliminarte a ti mismo.', 'warning')
        return redirect(url_for('admin.gestionar_usuarios'))
    try:
        Empleado.query.filter_by(user_id=usuario.id).update({'user_id': None})
        db.session.delete(usuario)
        db.session.commit()
        flash('Usuario eliminado.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error: {str(e)}', 'danger')
    return redirect(url_for('admin.gestionar_usuarios'))

@admin_bp.route('/usuarios/toggle/<int:id>', methods=['POST'])
@admin_required
def toggle_usuario(id):
    usuario = User.query.get_or_404(id)
    if usuario.id == current_user.id:
        flash('No puedes desactivarte a ti mismo.', 'warning')
        return redirect(url_for('admin.gestionar_usuarios'))
    usuario.activo = not usuario.activo
    db.session.commit()
    estado = 'activado' if usuario.activo else 'desactivado'
    flash(f'Usuario {estado}.', 'success')
    return redirect(url_for('admin.gestionar_usuarios'))

@admin_bp.route('/empleados')
@admin_required
def gestionar_empleados():
    empleados = Empleado.query.order_by(Empleado.nombre).all()
    
    # Obtener usuarios para mostrar
    usuarios = {u.id: u.username for u in User.query.all()}
    
    return render_template('admin/empleados.html', empleados=empleados, usuarios=usuarios)

@admin_bp.route('/empleados/nuevo', methods=['GET', 'POST'])
@admin_required
def nuevo_empleado():
    if request.method == 'POST':
        nombre = request.form.get('nombre', '').strip()
        telefono = request.form.get('telefono', '').strip()
        email = request.form.get('email', '').strip()
        cargo = request.form.get('cargo', 'Empleado').strip()
        username = request.form.get('username', '').strip().lower()
        password = request.form.get('password', '').strip()
        
        if not nombre:
            flash('El nombre del colaborador es obligatorio.', 'warning')
            return render_template('admin/form_empleado.html')
        
        # Autogenerar un usuario limpio si no fue ingresado
        if not username:
            clean_name = re.sub(r'[^a-zA-Z0-9]', '', nombre.lower())
            username = clean_name[:12] if clean_name else 'empleado'
            count = 1
            base_user = username
            while User.query.filter_by(username=username).first():
                username = f"{base_user}{count}"
                count += 1
                
        password_generada = not password
        if password_generada:
            password = secrets.token_urlsafe(8)
            
        existente = User.query.filter(func.lower(User.username) == username).first()
        if existente:
            flash(f'El usuario "{username}" ya existe en el sistema. Ingrese un usuario diferente.', 'warning')
            return render_template('admin/form_empleado.html')
        
        try:
            user = User(
                username=username,
                nombre=nombre,
                email=email,
                telefono=telefono,
                rol=cargo.lower() if cargo else 'empleado',
                activo=True
            )
            user.password = password
            db.session.add(user)
            db.session.flush()
            
            empleado = Empleado(
                nombre=nombre,
                telefono=telefono,
                email=email,
                cargo=cargo,
                activo=True,
                user_id=user.id
            )
            db.session.add(empleado)
            db.session.commit()
            
            flash(f'¡Empleado {nombre} registrado exitosamente con el usuario "{username}"!', 'success')
            if password_generada:
                flash(f'Contraseña temporal de {username}: {password} (anótela, no se volverá a mostrar).', 'warning')
            return redirect(url_for('admin.gestionar_empleados'))
        except Exception as e:
            db.session.rollback()
            print(f"[ERROR] Error al guardar empleado: {e}")
            flash(f'Error al guardar el empleado: {str(e)}', 'danger')
            return render_template('admin/form_empleado.html')
    
    return render_template('admin/form_empleado.html')

@admin_bp.route('/empleados/editar/<int:id>', methods=['GET', 'POST'])
@admin_required
def editar_empleado(id):
    empleado = Empleado.query.get_or_404(id)
    user = db.session.get(User, empleado.user_id) if empleado.user_id else None
    
    if request.method == 'POST':
        empleado.nombre = request.form.get('nombre', '').strip()
        empleado.telefono = request.form.get('telefono', '').strip()
        empleado.email = request.form.get('email', '').strip()
        empleado.cargo = request.form.get('cargo', 'Empleado').strip()
        
        nueva_pass = request.form.get('password', '').strip()
        if nueva_pass and user:
            user.password = nueva_pass
            
        if user:
            user.nombre = empleado.nombre
            user.email = empleado.email
            user.telefono = empleado.telefono
            # Editar la ficha de un administrador no debe quitarle el acceso.
            if user.rol != 'admin':
                user.rol = empleado.cargo.lower() if empleado.cargo else 'empleado'
        
        try:
            db.session.commit()
            flash(f'Empleado {empleado.nombre} actualizado correctamente.', 'success')
            return redirect(url_for('admin.gestionar_empleados'))
        except Exception as e:
            db.session.rollback()
            print(f"[ERROR] Error al editar empleado: {e}")
            flash(f'Error al actualizar: {str(e)}', 'danger')
            return render_template('admin/form_empleado.html', empleado=empleado)
    
    return render_template('admin/form_empleado.html', empleado=empleado)

@admin_bp.route('/empleados/eliminar/<int:id>', methods=['POST'])
@admin_required
def eliminar_empleado(id):
    empleado = Empleado.query.get_or_404(id)
    nombre = empleado.nombre
    try:
        user = db.session.get(User, empleado.user_id) if empleado.user_id else None
        TurnoEmpleado.query.filter_by(empleado_id=empleado.id).delete()
        HorarioEmpleado.query.filter_by(empleado_id=empleado.id).delete()
        db.session.delete(empleado)
        mensaje = f'Empleado {nombre} eliminado.'
        if user and user.rol != 'admin':
            user.activo = False
            mensaje += f' Su usuario "{user.username}" quedó desactivado.'
        db.session.commit()
        flash(mensaje, 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error: {str(e)}', 'danger')
    return redirect(url_for('admin.gestionar_empleados'))

@admin_bp.route('/empleados/reportes')
@admin_required
def reportes_empleados():
    hoy = datetime.now().date()
    
    desde_diario = datetime.combine(hoy, datetime.min.time())
    hasta_diario = datetime.combine(hoy, datetime.max.time())
    
    # Quincenas de nómina: del 1 al 15 y del 16 a fin de mes.
    desde_quincenal = datetime.combine(hoy.replace(day=1 if hoy.day <= 15 else 16), datetime.min.time())
    hasta_quincenal = hasta_diario
    
    desde_mensual = datetime.combine(hoy.replace(day=1), datetime.min.time())
    hasta_mensual = hasta_diario
    
    empleados = Empleado.query.filter_by(activo=True).all()
    
    ventas_empleados = []
    for emp in empleados:
        diario = db.session.query(func.sum(ConsumoPOS.monto)).filter(
            ConsumoPOS.empleado_id == emp.id,
            ConsumoPOS.fecha >= desde_diario,
            ConsumoPOS.fecha <= hasta_diario
        ).scalar() or 0
        
        quincenal = db.session.query(func.sum(ConsumoPOS.monto)).filter(
            ConsumoPOS.empleado_id == emp.id,
            ConsumoPOS.fecha >= desde_quincenal,
            ConsumoPOS.fecha <= hasta_quincenal
        ).scalar() or 0
        
        mensual = db.session.query(func.sum(ConsumoPOS.monto)).filter(
            ConsumoPOS.empleado_id == emp.id,
            ConsumoPOS.fecha >= desde_mensual,
            ConsumoPOS.fecha <= hasta_mensual
        ).scalar() or 0
        
        ventas_empleados.append({
            'empleado': emp,
            'diario': diario,
            'quincenal': quincenal,
            'mensual': mensual
        })
    
    return render_template('admin/reportes_empleados.html', ventas=ventas_empleados, hoy=hoy)

@admin_bp.route('/horarios')
@admin_required
def horarios_empleados():
    hoy = datetime.now().date()
    inicio_semana = hoy - timedelta(days=hoy.weekday())
    fin_semana = inicio_semana + timedelta(days=6)
    
    horarios = TurnoEmpleado.query.join(Empleado).filter(
        TurnoEmpleado.fecha >= inicio_semana,
        TurnoEmpleado.fecha <= fin_semana
    ).order_by(TurnoEmpleado.fecha.desc(), TurnoEmpleado.hora_entrada.desc()).all()
    
    empleados = Empleado.query.order_by(Empleado.nombre).all()
    
    return render_template('admin/horarios.html', 
                         horarios=horarios, 
                         empleados=empleados,
                         hoy=hoy, 
                         inicio_semana=inicio_semana, 
                         fin_semana=fin_semana)

@admin_bp.route('/horarios/iniciar', methods=['POST'])
@admin_required
def iniciar_horario():
    empleado = db.session.get(Empleado, request.form.get('empleado_id', type=int) or 0)
    if not empleado:
        flash('Seleccione un empleado.', 'warning')
        return redirect(url_for('admin.horarios_empleados'))
    
    _, creado = abrir_turno(empleado)
    if not creado:
        flash('Este empleado ya tiene un turno activo.', 'warning')
        return redirect(url_for('admin.horarios_empleados'))
    
    db.session.commit()
    flash('Turno iniciado exitosamente.', 'success')
    return redirect(url_for('admin.horarios_empleados'))

@admin_bp.route('/horarios/finalizar/<int:id>', methods=['POST'])
@admin_required
def finalizar_horario(id):
    turno = TurnoEmpleado.query.get_or_404(id)
    if turno.hora_salida:
        flash('Este turno ya estaba finalizado.', 'warning')
        return redirect(url_for('admin.horarios_empleados'))
    cerrar_turno(turno)
    db.session.commit()
    flash('Turno finalizado.', 'success')
    return redirect(url_for('admin.horarios_empleados'))
