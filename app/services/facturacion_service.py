from datetime import datetime
from decimal import Decimal

from app import db
from app.models import ConfigHotel, Factura, Habitacion
from app.services.email_service import EmailService
from app.services.reservas_service import reserva_actual

# Identificación que usa la DIAN para "consumidor final" cuando no hay documento.
NIT_CONSUMIDOR_FINAL = '222222222222'


class FacturacionService:
    @staticmethod
    def generar_numero_factura():
        ultima_factura = Factura.query.order_by(Factura.id.desc()).first()
        year = datetime.now().year
        if not ultima_factura:
            return f"FACE-{year}-0001"
        try:
            consecutivo = int(ultima_factura.numero_factura.split('-')[-1]) + 1
        except ValueError:
            consecutivo = ultima_factura.id + 1
        return f"FACE-{year}-{consecutivo:04d}"

    @staticmethod
    def facturar(reserva, metodo_pago=None, direccion=None):
        """Factura el saldo pendiente y marca la reserva como pagada (sin commit).

        Lanza ValueError si no queda nada por facturar, para no emitir dos
        facturas por la misma estancia.
        """
        saldo = reserva.saldo_pendiente
        if saldo <= 0:
            raise ValueError('Esta reserva ya está facturada y no tiene saldo pendiente.')

        factura = Factura(
            reservacion=reserva,
            numero_factura=FacturacionService.generar_numero_factura(),
            subtotal=saldo,
            impuesto=0,
            total=saldo,
            nombre_cliente=reserva.nombre_cliente or 'Consumidor final',
            nit_cliente=reserva.cedula_nit or NIT_CONSUMIDOR_FINAL,
            tipo_documento=reserva.tipo_documento,
            direccion_cliente=direccion,
            metodo_pago=metodo_pago or (reserva.metodo_pago or 'Efectivo').capitalize(),
            estado='pagada',
            email_cliente=reserva.email_cliente,
        )
        db.session.add(factura)
        reserva.pagado = True
        db.session.flush()
        return factura

    @staticmethod
    def detalle(factura):
        """(consumos, total_extras, costo_noches) que cubre esta factura.

        Una reserva puede tener una segunda factura solo con los consumos
        hechos después de la primera.
        """
        reserva = factura.reservacion
        anteriores = [f.fecha_emision for f in reserva.facturas if f.id < factura.id]
        desde = max(anteriores) if anteriores else None
        consumos = [
            c for c in reserva.consumos_pos
            if c.fecha <= factura.fecha_emision and (desde is None or c.fecha > desde)
        ]
        total_extras = sum((c.monto for c in consumos), Decimal('0'))
        return consumos, total_extras, factura.total - total_extras

    @staticmethod
    def enviar(factura):
        """Envía la factura por correo y registra el resultado."""
        reserva = factura.reservacion
        if not reserva or not reserva.email_cliente:
            return False
        config = ConfigHotel.query.first() or ConfigHotel()
        enviado = EmailService.enviar_factura(factura, reserva, reserva.habitacion, config)
        if enviado:
            factura.correo_enviado = True
            db.session.commit()
        return enviado

    @staticmethod
    def realizar_checkout(habitacion_id, metodo_pago=None):
        habitacion = db.get_or_404(Habitacion, habitacion_id)
        reserva = reserva_actual(habitacion)
        if not reserva:
            raise ValueError('No se encontró una reserva activa para esta habitación.')

        try:
            if reserva.saldo_pendiente > 0:
                factura = FacturacionService.facturar(reserva, metodo_pago)
                nueva = True
            elif reserva.facturas:
                factura = max(reserva.facturas, key=lambda f: f.id)
                nueva = False
            else:
                raise ValueError('La reserva no tiene ningún valor por facturar.')

            reserva.estado = 'finalizada'
            habitacion.estado = 'Mantenimiento'
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise

        if nueva:
            FacturacionService.enviar(factura)
        return factura
