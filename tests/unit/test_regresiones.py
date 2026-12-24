"""Pruebas de regresión de los errores corregidos en caja, reservas y permisos."""
import re
from datetime import datetime, timedelta

import pytest
from flask import g

from app.models import (
    ClienteFactura, ConsumoPOS, Empleado, Factura, Habitacion, Reservacion, TurnoEmpleado, User
)

pytestmark = pytest.mark.unit

HOY = datetime.combine(datetime.now().date(), datetime.min.time())


@pytest.fixture
def crear_reserva(db, sample_habitacion):
    def _crear(inicio=0, fin=2, estado='activa', **extra):
        datos = dict(
            habitacion_id=sample_habitacion.id,
            fecha_inicio=HOY + timedelta(days=inicio),
            fecha_fin=HOY + timedelta(days=fin),
            codigo=Reservacion.generar_codigo(),
            estado=estado,
            nombre_cliente='Ana Ruiz',
            total_pago=300000,
        )
        datos.update(extra)
        reserva = Reservacion(**datos)
        db.session.add(reserva)
        db.session.commit()
        return reserva
    return _crear


@pytest.fixture
def recepcion(login_staff, recepcion_user, db):
    """Sesión de recepción con ficha de empleado de id distinto al del usuario."""
    db.session.add(Empleado(nombre='Relleno 1'))
    db.session.add(Empleado(nombre='Relleno 2'))
    db.session.add(Empleado(nombre=recepcion_user.nombre, cargo='Recepcionista', user_id=recepcion_user.id))
    db.session.commit()
    login_staff(recepcion_user.username, 'recep123')
    return recepcion_user


@pytest.fixture
def huesped(db, client):
    user = User(username='h@ejemplo.com', email='h@ejemplo.com', nombre='Huésped', rol='cliente', activo=True)
    user.password = 'password123'
    db.session.add(user)
    db.session.commit()
    client.post('/huespedes/login', data={'email': 'h@ejemplo.com', 'password': 'password123'})
    return user


def reservar_en_linea(client, habitacion, inicio, fin, email='x@ejemplo.com'):
    return client.post('/huespedes/habitaciones', data={
        'habitacion_id': habitacion.id,
        'fecha_inicio': (HOY + timedelta(days=inicio)).strftime('%Y-%m-%d'),
        'fecha_fin': (HOY + timedelta(days=fin)).strftime('%Y-%m-%d'),
        'nombre': 'X', 'email': email, 'telefono': '300',
    })


# --- Permisos -------------------------------------------------------------

def test_huesped_no_entra_al_area_de_personal(client, huesped, crear_reserva, db):
    reserva = crear_reserva()
    factura = Factura(reservacion_id=reserva.id, numero_factura='FACE-2026-0001', subtotal=1, total=1,
                      nombre_cliente='A', nit_cliente='1')
    db.session.add(factura)
    db.session.commit()

    for ruta in ('/staff/pos/caja', f'/staff/pos/cargar_consumo/{reserva.id}',
                 f'/staff/facturacion/checkout/{reserva.habitacion_id}',
                 f'/staff/reportes/factura_gen/{reserva.id}',
                 f'/staff/reportes/imprimir_factura/{factura.id}'):
        assert client.get(ruta).status_code == 302, ruta

    client.post(f'/staff/pos/cargar_consumo/{reserva.id}', data={'producto': 'X', 'monto': '50'})
    assert ConsumoPOS.query.count() == 0


def test_usuario_desactivado_pierde_la_sesion(client, recepcion, db):
    assert client.get('/staff/recepcion/dashboard').status_code == 200
    recepcion.activo = False
    db.session.commit()
    g.pop('_login_user', None)  # el contexto de la prueba dura más que una petición
    assert client.get('/staff/recepcion/dashboard').status_code == 302


# --- Disponibilidad -------------------------------------------------------

@pytest.mark.parametrize('estado', ['activa', 'checkin', 'pendiente_verificacion', 'facturada'])
def test_no_se_reserva_sobre_fechas_apartadas(client, crear_reserva, sample_habitacion, estado):
    crear_reserva(3, 6, estado)
    reservar_en_linea(client, sample_habitacion, 4, 5)
    assert Reservacion.query.count() == 1


def test_se_puede_entrar_el_dia_que_otro_sale(client, crear_reserva, sample_habitacion):
    crear_reserva(3, 6)
    reservar_en_linea(client, sample_habitacion, 6, 8)
    reservar_en_linea(client, sample_habitacion, 1, 3)
    assert Reservacion.query.count() == 3


def test_solo_el_primero_en_confirmar_se_queda_la_habitacion(client, crear_reserva):
    primera = crear_reserva(3, 5, 'pendiente_pago')
    segunda = crear_reserva(3, 5, 'pendiente_pago')
    client.post(f'/huespedes/procesar_pago/{primera.id}', data={'metodo_pago': 'efectivo'})
    client.post(f'/huespedes/procesar_pago/{segunda.id}', data={'metodo_pago': 'efectivo'})
    assert (primera.estado, segunda.estado) == ('activa', 'cancelada')


def test_metodo_de_pago_desconocido_no_marca_pagada(client, crear_reserva):
    reserva = crear_reserva(3, 5, 'pendiente_pago')
    client.post(f'/huespedes/procesar_pago/{reserva.id}', data={'metodo_pago': 'tarjeta'})
    assert reserva.estado == 'pendiente_pago'
    assert not reserva.pagado


def test_cancelar_reserva_futura_no_libera_al_huesped_actual(client, crear_reserva, sample_habitacion, db):
    crear_reserva(-1, 2, 'checkin')
    futura = crear_reserva(5, 7)
    sample_habitacion.estado = 'Ocupada'
    db.session.commit()
    client.post('/huespedes/cancelar_codigo', data={'codigo': futura.codigo})
    assert futura.estado == 'cancelada'
    assert sample_habitacion.estado == 'Ocupada'


def test_huesped_no_cancela_por_get_ni_una_estancia_cerrada(client, huesped, crear_reserva):
    reserva = crear_reserva(estado='completada', usuario_id=huesped.id)
    assert client.get(f'/huespedes/cancelar/{reserva.id}').status_code == 405
    client.post(f'/huespedes/cancelar/{reserva.id}')
    assert reserva.estado == 'completada'


# --- Recepción, consumos y caja -------------------------------------------

def test_formulario_de_empleado_crea_la_reserva(client, recepcion, sample_habitacion):
    """Los nombres se leen del HTML real: antes no coincidían con el backend."""
    url = f'/staff/empleado/reserva/nueva/{sample_habitacion.id}'
    html = client.get(url).get_data(as_text=True)
    for campo in ('nombre', 'telefono', 'email_huesped', 'fecha_ingreso', 'fecha_salida', 'cedula'):
        assert f'name="{campo}"' in html
    client.post(url, data={
        'nombre': 'Luis', 'telefono': '300', 'cedula': '1', 'email_huesped': 'l@ejemplo.com',
        'fecha_ingreso': HOY.strftime('%Y-%m-%d'),
        'fecha_salida': (HOY + timedelta(days=1)).strftime('%Y-%m-%d'),
    })
    reserva = Reservacion.query.one()
    ficha = Empleado.query.filter_by(user_id=recepcion.id).one()
    assert reserva.email_cliente == 'l@ejemplo.com'
    assert reserva.empleado_id == ficha.id != recepcion.id


def test_checkin_se_guarda(client, recepcion, crear_reserva, sample_habitacion):
    reserva = crear_reserva()
    client.post(f'/staff/empleado/reserva/{reserva.id}/accion', data={'accion': 'checkin'})
    assert reserva.estado == 'checkin'
    assert sample_habitacion.estado == 'Ocupada'


def test_checkout_exige_haber_cobrado(client, recepcion, crear_reserva, sample_habitacion, db):
    reserva = crear_reserva(estado='checkin')
    sample_habitacion.estado = 'Ocupada'
    db.session.commit()
    accion = f'/staff/empleado/reserva/{reserva.id}/accion'
    client.post(accion, data={'accion': 'checkout'})
    assert reserva.estado == 'checkin'
    client.post(f'/staff/empleado/cobrar/{reserva.id}')
    client.post(accion, data={'accion': 'checkout'})
    assert reserva.estado == 'completada'
    assert sample_habitacion.estado == 'Disponible'


def test_caja_cobra_con_la_url_que_dibuja_la_pagina(client, recepcion, crear_reserva):
    crear_reserva(cedula_nit=None)
    html = client.get('/staff/empleado/facturacion').get_data(as_text=True)
    url = re.search(r'abrirModalPago\("([^"]+)"', html).group(1)
    assert client.post(url, data={'factura_electronica': 'no', 'imprimir': 'no'}).status_code == 302
    factura = Factura.query.one()
    assert float(factura.total) == 300000
    assert factura.nit_cliente


def test_no_se_factura_dos_veces_y_el_extra_va_aparte(client, recepcion, crear_reserva, sample_habitacion, db):
    reserva = crear_reserva(estado='checkin')
    sample_habitacion.estado = 'Ocupada'
    db.session.commit()
    cobrar = f'/staff/empleado/cobrar/{reserva.id}'
    client.post(cobrar)
    client.post(cobrar)
    assert Factura.query.count() == 1

    client.post(f'/staff/pos/cargar_consumo/{reserva.id}', data={'producto': 'Cena', 'monto': '20000'})
    assert not reserva.pagado
    client.post(cobrar)
    assert [float(f.total) for f in Factura.query.order_by(Factura.id)] == [300000, 20000]


@pytest.mark.parametrize('ruta', ['/staff/pos/cargar_consumo/{}', '/staff/empleado/consumo/agregar/{}'])
def test_consumo_suma_al_total_y_queda_a_nombre_del_empleado(client, recepcion, crear_reserva, ruta):
    reserva = crear_reserva()
    client.post(ruta.format(reserva.id), data={'producto': 'Desayuno', 'monto': '25000'})
    consumo = ConsumoPOS.query.one()
    assert float(reserva.total_pago) == 325000
    assert consumo.empleado_id == Empleado.query.filter_by(user_id=recepcion.id).one().id
    for malo in ('-5', '0', 'abc', 'NaN', 'Infinity', ''):
        assert client.post(ruta.format(reserva.id), data={'producto': 'X', 'monto': malo}).status_code == 302
    assert ConsumoPOS.query.count() == 1


def test_panel_muestra_al_huesped_actual_y_no_al_futuro(client, recepcion, crear_reserva, sample_habitacion, db):
    crear_reserva(-1, 2, 'checkin', nombre_cliente='Huesped Actual')
    crear_reserva(5, 7, 'cancelada', nombre_cliente='Huesped Futuro')
    sample_habitacion.estado = 'Ocupada'
    db.session.commit()
    html = client.get('/staff/recepcion/dashboard').get_data(as_text=True)
    assert 'Huesped Actual' in html
    assert 'Huesped Futuro' not in html


def test_habitacion_ocupada_sin_reserva_sigue_visible(client, recepcion, sample_habitacion, db):
    sample_habitacion.estado = 'Ocupada'
    db.session.commit()
    for ruta in ('/staff/recepcion/dashboard', '/staff/empleado/recepcion'):
        assert 'Sin reserva asociada' in client.get(ruta).get_data(as_text=True)


def test_nombre_del_huesped_no_inyecta_codigo_en_caja(client, recepcion, crear_reserva):
    crear_reserva(nombre_cliente="x');alert('1")
    assert "alert('1" not in client.get('/staff/empleado/facturacion').get_data(as_text=True)
    assert '&#39;);alert(' not in client.get('/staff/empleado/facturacion').get_data(as_text=True).split('onclick=')[1].split('>')[0]


# --- Turnos, usuarios y reportes ------------------------------------------

def test_entrar_dos_veces_no_duplica_el_turno(client, recepcion, login_staff):
    login_staff(recepcion.username, 'recep123')
    assert TurnoEmpleado.query.count() == 1
    client.get('/staff/logout')
    assert TurnoEmpleado.query.one().estado == 'completado'


def test_dashboard_admin_muestra_ingresos_y_pagos_por_verificar(client, login_staff, admin_user, crear_reserva, db):
    reserva = crear_reserva(estado='pendiente_verificacion')
    db.session.add(Factura(reservacion_id=reserva.id, numero_factura='FACE-2026-0007', subtotal=77000,
                           total=77000, nombre_cliente='A', nit_cliente='1'))
    db.session.commit()
    login_staff(admin_user.username, 'admin123')
    html = client.get('/staff/admin/').get_data(as_text=True)
    assert '77,000' in html
    assert 'FACE-2026-0007' in html
    assert reserva.codigo in html


def test_editar_usuario_conserva_correo_y_rol_de_cliente(client, login_staff, admin_user, db):
    cliente = User(username='c@e.com', email='c@e.com', nombre='C', telefono='1', rol='cliente')
    cliente.password = 'password123'
    db.session.add(cliente)
    db.session.commit()
    login_staff(admin_user.username, 'admin123')
    url = f'/staff/admin/usuarios/editar/{cliente.id}'
    assert re.search(r'value="cliente"\s+selected', client.get(url).get_data(as_text=True))
    client.post(url, data={'nombre': 'C2', 'rol': 'cliente', 'password': ''})
    assert (cliente.nombre, cliente.email, cliente.telefono) == ('C2', 'c@e.com', '1')


def test_empleado_nuevo_no_recibe_clave_conocida(client, login_staff, admin_user):
    login_staff(admin_user.username, 'admin123')
    client.post('/staff/admin/empleados/nuevo', data={'nombre': 'Pepe', 'cargo': 'Camarero'})
    assert not User.query.filter_by(username='pepe').one().check_password('123456')


def test_resumen_diario_no_cuenta_dos_veces_los_consumos(client, login_staff, admin_user, crear_reserva):
    reserva = crear_reserva()
    login_staff(admin_user.username, 'admin123')
    client.post(f'/staff/pos/cargar_consumo/{reserva.id}', data={'producto': 'Spa', 'monto': '50000'})
    html = client.get('/staff/reportes/resumen_diario').get_data(as_text=True)
    assert '350,000' in html
    assert '400,000' not in html


def test_fechas_invalidas_en_reportes_no_rompen(client, login_staff, admin_user):
    login_staff(admin_user.username, 'admin123')
    assert client.get('/staff/reportes/historial?fecha_inicio=x&habitacion_id=y').status_code == 200
    assert client.get('/staff/reportes/resumen_diario?fecha=x').status_code == 200


def test_pagina_404_propia(client):
    respuesta = client.get('/no-existe')
    assert respuesta.status_code == 404
    assert 'Página Extraviada' in respuesta.get_data(as_text=True)


def test_todas_las_paginas_get_responden(app, client, login_staff, admin_user, crear_reserva, hotel_config, db):
    """Recorre las rutas GET como administrador: ninguna debe dar error 500."""
    reserva = crear_reserva(estado='checkin')
    reserva.habitacion.estado = 'Ocupada'
    db.session.add(Factura(reservacion_id=reserva.id, numero_factura='FACE-2026-0001', subtotal=1, total=1,
                           nombre_cliente='A', nit_cliente='1'))
    db.session.add(ClienteFactura(nit='1', nombre="O'Brien"))
    db.session.add(Empleado(nombre='E', cargo='Camarero'))
    db.session.commit()
    login_staff(admin_user.username, 'admin123')
    for regla in app.url_map.iter_rules():
        if 'GET' not in regla.methods or regla.endpoint == 'static' or 'logout' in regla.endpoint:
            continue
        url = regla.rule
        for arg in regla.arguments:
            url = re.sub(rf'<(\w+:)?{arg}>', '1', url)
        assert client.get(url).status_code in (200, 302), url


def test_formularios_post_llevan_csrf():
    """Un formulario POST sin token siempre falla en producción."""
    import pathlib
    raiz = pathlib.Path(__file__).parents[2] / 'app' / 'templates'
    for archivo in raiz.rglob('*.html'):
        for form in re.findall(r'<form\b.*?</form>', archivo.read_text(encoding='utf-8'), re.S):
            if re.search(r'method="post"', form, re.I):
                assert 'csrf_token' in form, archivo


def test_editar_habitacion_conserva_tipo_y_camas(client, db, login_staff, admin_user, sample_habitacion):
    """El formulario no ofrecía los tipos reales y el navegador bloqueaba el guardado."""
    sample_habitacion.tipo = 'Cabaña Especial'
    sample_habitacion.tipo_camas = 'Queen Size'
    db.session.commit()
    login_staff(admin_user.username, 'admin123')
    html = client.get(f'/staff/admin/habitaciones/editar/{sample_habitacion.id}').get_data(as_text=True)
    assert '<option value="Cabaña Especial" selected>' in html
    assert '<option value="Queen Size" selected>' in html


def test_dashboard_admin_muestra_ocupacion_real(client, db, login_staff, admin_user, sample_habitacion):
    sample_habitacion.estado = 'Ocupada'
    db.session.commit()
    login_staff(admin_user.username, 'admin123')
    html = client.get('/staff/admin/', follow_redirects=True).get_data(as_text=True)
    assert '1 de 1 habitaciones ocupadas' in html
    assert '98.4%' not in html
