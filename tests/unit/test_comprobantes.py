"""Los comprobantes de pago solo los puede abrir el personal."""
import os

import pytest

from app.models import User

pytestmark = pytest.mark.unit

ARCHIVO = 'prueba_privada.pdf'


@pytest.fixture
def reserva(app, db, sample_reserva):
    carpeta = os.path.join(app.static_folder, 'uploads', 'comprobantes')
    os.makedirs(carpeta, exist_ok=True)
    ruta = os.path.join(carpeta, ARCHIVO)
    with open(ruta, 'wb') as f:
        f.write(b'%PDF-privado')
    sample_reserva.comprobante_pago = ARCHIVO
    db.session.commit()
    yield sample_reserva
    os.remove(ruta)


@pytest.mark.parametrize('ruta', [
    f'uploads/comprobantes/{ARCHIVO}',
    f'./uploads/comprobantes/{ARCHIVO}',
    f'css/../uploads/comprobantes/{ARCHIVO}',
    f'css/%2e%2e/uploads/comprobantes/{ARCHIVO}',
    f'/uploads/comprobantes/{ARCHIVO}',
])
def test_url_publica_bloqueada(client, reserva, ruta):
    r = client.get(f'/static/{ruta}', follow_redirects=True)
    assert r.status_code == 404
    assert b'privado' not in r.data


def test_estaticos_normales_siguen_disponibles(client):
    r = client.get('/static/css/style.css')
    assert r.status_code == 200


def test_sin_sesion_redirige(client, reserva):
    r = client.get(f'/staff/recepcion/comprobante/{reserva.id}')
    assert r.status_code == 302 and '/login' in r.location


def test_huesped_no_puede_abrirlo(client, db, reserva):
    user = User(username='h@ejemplo.com', email='h@ejemplo.com', nombre='H', rol='cliente', activo=True)
    user.password = 'password123'
    db.session.add(user)
    db.session.commit()
    client.post('/huespedes/login', data={'email': 'h@ejemplo.com', 'password': 'password123'})
    r = client.get(f'/staff/recepcion/comprobante/{reserva.id}')
    assert r.status_code == 302 and b'privado' not in r.data


def test_personal_lo_abre_sin_cache(client, reserva, login_staff, recepcion_user):
    login_staff(recepcion_user.username, 'recep123')
    r = client.get(f'/staff/recepcion/comprobante/{reserva.id}')
    assert r.status_code == 200 and r.data == b'%PDF-privado'
    assert 'no-store' in r.headers['Cache-Control']


def test_comprobante_inexistente_avisa(client, db, sample_reserva, login_staff, recepcion_user):
    login_staff(recepcion_user.username, 'recep123')
    for nombre in (None, 'perdido.jpg'):
        sample_reserva.comprobante_pago = nombre
        db.session.commit()
        r = client.get(f'/staff/recepcion/comprobante/{sample_reserva.id}', follow_redirects=True)
        assert 'comprobante no está disponible' in r.get_data(as_text=True)


def test_paneles_enlazan_la_ruta_protegida(client, db, reserva, login_staff, admin_user):
    reserva.estado = 'pendiente_verificacion'
    db.session.commit()
    login_staff(admin_user.username, 'admin123')
    for url in ('/staff/admin/', '/staff/recepcion/dashboard'):
        html = client.get(url).get_data(as_text=True)
        assert f'/comprobante/{reserva.id}"' in html, url
        assert 'uploads/comprobantes' not in html, url
