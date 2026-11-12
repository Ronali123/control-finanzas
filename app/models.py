"""Modelos SQLAlchemy. Todos los montos en CLP son enteros (nunca float)."""
from datetime import date

from sqlalchemy import event

from .db import db
from .services import fechas

TIPOS_CUENTA = ("principal", "ahorro", "efectivo")
TIPOS_CATEGORIA = ("ingreso", "gasto")
TIPOS_MOVIMIENTO = ("ingreso", "gasto", "transferencia", "pago_tarjeta", "avance", "deposito", "retiro")
TIPOS_GASTO_PROGRAMADO = ("fijo", "variable_recurrente")
TIPOS_CREDITO = ("hipotecario", "consumo")
MONEDAS_CREDITO = ("CLP", "UF")


class Cuenta(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), nullable=False)
    banco = db.Column(db.String(80))
    tipo = db.Column(db.String(12), nullable=False, default="ahorro")
    saldo_inicial = db.Column(db.Integer, nullable=False, default=0)
    activa = db.Column(db.Boolean, nullable=False, default=True)


class Categoria(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), nullable=False)
    tipo = db.Column(db.String(10), nullable=False, default="gasto")
    color = db.Column(db.String(7), nullable=False, default="#64748b")
    icono = db.Column(db.String(16), nullable=False, default="🏷️")
    presupuesto_sugerido = db.Column(db.Integer)
    activa = db.Column(db.Boolean, nullable=False, default=True)
    # Categoría general a la que pertenece (solo dos niveles). Vacío = es una categoría general o va sola.
    padre_id = db.Column(db.Integer, db.ForeignKey("categoria.id"))

    padre = db.relationship("Categoria", remote_side=[id], backref="subcategorias")

    @property
    def etiqueta(self) -> str:
        """Ícono y nombre; las subcategorías se muestran como «General › Sub»."""
        return f"{self.icono} {self.padre.nombre} › {self.nombre}" if self.padre else f"{self.icono} {self.nombre}"


class PresupuestoMensual(db.Model):
    """Monto que quiero gastar en una categoría durante un mes."""
    __table_args__ = (db.UniqueConstraint("mes", "categoria_id"),)

    id = db.Column(db.Integer, primary_key=True)
    mes = db.Column(db.String(7), nullable=False, index=True)  # 'YYYY-MM'
    categoria_id = db.Column(db.Integer, db.ForeignKey("categoria.id"), nullable=False)
    monto = db.Column(db.Integer, nullable=False)

    categoria = db.relationship("Categoria")


class Movimiento(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    fecha = db.Column(db.Date, nullable=False, index=True)
    monto = db.Column(db.Integer, nullable=False)
    descripcion = db.Column(db.String(200), nullable=False, default="")
    tipo = db.Column(db.String(14), nullable=False)
    categoria_id = db.Column(db.Integer, db.ForeignKey("categoria.id"))
    cuenta_id = db.Column(db.Integer, db.ForeignKey("cuenta.id"))
    # destino de una transferencia (el origen es cuenta_id)
    cuenta_destino_id = db.Column(db.Integer, db.ForeignKey("cuenta.id"))
    # gasto con tarjeta (cuenta_id queda vacío), pago de tarjeta o avance
    tarjeta_id = db.Column(db.Integer, db.ForeignKey("tarjeta_credito.id"))
    # compra/avance de tarjeta que originó este movimiento
    compra_tarjeta_id = db.Column(db.Integer, db.ForeignKey("compra_tarjeta.id"))
    # estado de cuenta al que corresponde un pago de tarjeta (o los intereses/comisiones de ese estado)
    estado_cuenta_id = db.Column(db.Integer, db.ForeignKey("estado_cuenta_tarjeta.id"))
    # si el ingreso viene de un ingreso recurrente marcado como recibido
    ingreso_programado_id = db.Column(db.Integer, db.ForeignKey("ingreso_programado.id"))
    notas = db.Column(db.Text)
    etiquetas = db.Column(db.String(200))
    # solo en pago_tarjeta: "facturacion" (monto del estado de cuenta) o "anticipado" (compras ya registradas); vacío = anticipado
    tipo_pago = db.Column(db.String(12))
    # mes al que pertenece el movimiento ('YYYY-MM'); por defecto el de su fecha, pero puede ser otro
    # (p. ej. el sueldo del 25/10 que paga noviembre)
    mes = db.Column(db.String(7), index=True)

    categoria = db.relationship("Categoria")
    cuenta = db.relationship("Cuenta", foreign_keys=[cuenta_id])
    cuenta_destino = db.relationship("Cuenta", foreign_keys=[cuenta_destino_id])
    tarjeta = db.relationship("TarjetaCredito")

    @property
    def mes_asignado(self) -> str:
        return self.mes or fechas.mes_clave(self.fecha)

    @property
    def editable(self) -> bool:
        """Solo los movimientos «simples» se editan; los de tarjeta se borran y se vuelven a registrar."""
        return self.tipo in ("ingreso", "gasto", "transferencia") and self.tarjeta_id is None

    @property
    def etiqueta_tipo(self) -> str:
        return {"ingreso": "Ingreso", "gasto": "Gasto", "transferencia": "Transferencia",
                "pago_tarjeta": "Pago de tarjeta", "avance": "Avance",
                "deposito": "Depósito en ahorro", "retiro": "Retiro de ahorro"}.get(self.tipo, self.tipo)


@event.listens_for(Movimiento, "before_insert")
@event.listens_for(Movimiento, "before_update")
def _mes_por_defecto(mapper, conexion, mov):
    if not mov.mes and mov.fecha:
        mov.mes = fechas.mes_clave(mov.fecha)


class AhorroGuardado(db.Model):
    """Decisión sobre el ahorro de un mes: guardado (enviado a una cuenta de ahorro, la caja fuerte) u omitido (no se ahorra
    este mes). Sin registro, el ahorro del mes solo está planificado."""
    id = db.Column(db.Integer, primary_key=True)
    mes = db.Column(db.String(7), nullable=False, unique=True)  # 'YYYY-MM'
    monto = db.Column(db.Integer, nullable=False)               # monto real guardado (0 si se omitió)
    estado = db.Column(db.String(10), nullable=False, default="guardado")  # guardado | omitido
    movimiento_id = db.Column(db.Integer, db.ForeignKey("movimiento.id"))  # la transferencia; vacío si se omitió

    movimiento = db.relationship("Movimiento")


class GastoProgramado(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), nullable=False)
    categoria_id = db.Column(db.Integer, db.ForeignKey("categoria.id"))
    tipo = db.Column(db.String(20), nullable=False, default="fijo")
    monto = db.Column(db.Integer, nullable=False)  # monto fijo, o estimado manual en variables
    dia_vencimiento = db.Column(db.Integer, nullable=False, default=1)
    cuenta_id = db.Column(db.Integer, db.ForeignKey("cuenta.id"))  # medio de pago habitual: una cuenta...
    tarjeta_id = db.Column(db.Integer, db.ForeignKey("tarjeta_credito.id"))  # ...o una tarjeta de crédito
    activo = db.Column(db.Boolean, nullable=False, default=True)

    categoria = db.relationship("Categoria")
    cuenta = db.relationship("Cuenta")
    tarjeta = db.relationship("TarjetaCredito")


class InstanciaGastoProgramado(db.Model):
    __table_args__ = (db.UniqueConstraint("gasto_programado_id", "mes"),)

    id = db.Column(db.Integer, primary_key=True)
    gasto_programado_id = db.Column(db.Integer, db.ForeignKey("gasto_programado.id"), nullable=False)
    mes = db.Column(db.String(7), nullable=False, index=True)  # 'YYYY-MM'
    monto_estimado = db.Column(db.Integer, nullable=False)
    monto_real = db.Column(db.Integer)
    estado = db.Column(db.String(10), nullable=False, default="pendiente")
    movimiento_id = db.Column(db.Integer, db.ForeignKey("movimiento.id"))

    gasto_programado = db.relationship("GastoProgramado", backref="instancias")
    movimiento = db.relationship("Movimiento")

    @property
    def fecha_vencimiento(self) -> date:
        año, mes = fechas.partir_mes(self.mes)
        return fechas.fecha_en_mes(año, mes, self.gasto_programado.dia_vencimiento)

    @property
    def diferencia(self) -> int | None:
        """Real - estimado (positivo = gastaste más de lo estimado)."""
        return None if self.monto_real is None else self.monto_real - self.monto_estimado


class TarjetaCredito(db.Model):
    """Ficha de la tarjeta. Las tasas son mensuales (centésimas de %: 2,10 % -> 210) y los CAE anuales,
    también en centésimas de %; todos informativos (el banco manda)."""
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), nullable=False)
    banco = db.Column(db.String(80))
    cupo_total = db.Column(db.Integer, nullable=False, default=0)
    # solo sirven para estimar periodos que aún no cargas (los periodos reales los escribes tú)
    dia_cierre = db.Column(db.Integer)
    dia_vencimiento = db.Column(db.Integer)
    tasa_interes_mensual = db.Column(db.Integer)  # tasa del crédito ROTATIVO
    tasa_cuotas = db.Column(db.Integer)           # tasa de las compras en cuotas
    tasa_avance = db.Column(db.Integer)           # tasa del avance en efectivo
    cae_rotativo = db.Column(db.Integer)
    cae_cuotas = db.Column(db.Integer)
    cae_avance = db.Column(db.Integer)
    cupo_utilizado_inicial = db.Column(db.Integer, nullable=False, default=0)  # deuda que ya tenía al empezar
    activa = db.Column(db.Boolean, nullable=False, default=True)


class CompraTarjeta(db.Model):
    """Compra (contado o en cuotas) o avance en efectivo hecho con una tarjeta."""
    id = db.Column(db.Integer, primary_key=True)
    tarjeta_id = db.Column(db.Integer, db.ForeignKey("tarjeta_credito.id"), nullable=False)
    fecha = db.Column(db.Date, nullable=False)
    descripcion = db.Column(db.String(200), nullable=False, default="")
    categoria_id = db.Column(db.Integer, db.ForeignKey("categoria.id"))
    tipo = db.Column(db.String(10), nullable=False, default="compra")  # compra | avance
    monto_total = db.Column(db.Integer, nullable=False)
    num_cuotas = db.Column(db.Integer, nullable=False, default=1)  # 1 = contado
    valor_cuota = db.Column(db.Integer, nullable=False)
    con_interes = db.Column(db.Boolean, nullable=False, default=False)
    cuenta_destino_id = db.Column(db.Integer, db.ForeignKey("cuenta.id"))  # avance: dónde cae el dinero

    tarjeta = db.relationship("TarjetaCredito", backref="compras")
    categoria = db.relationship("Categoria")
    cuenta_destino = db.relationship("Cuenta")


class EstadoCuentaTarjeta(db.Model):
    """Un periodo de facturación de la tarjeta. Se crea de antemano con sus fechas (desde, hasta y pagar hasta,
    que los periodos varían y los escribes tú) y se completa con los datos reales cuando llega el estado."""
    id = db.Column(db.Integer, primary_key=True)
    tarjeta_id = db.Column(db.Integer, db.ForeignKey("tarjeta_credito.id"), nullable=False)
    fecha_inicio = db.Column(db.Date, nullable=False)       # periodo facturado: desde
    fecha_cierre = db.Column(db.Date, nullable=False)       # periodo facturado: hasta (corte)
    fecha_vencimiento = db.Column(db.Date, nullable=False)  # pagar hasta
    # datos reales del estado de cuenta (vacíos hasta que lo ingresas)
    monto_facturado = db.Column(db.Integer)   # «pago facturado»: lo que evita intereses si se paga a tiempo
    pago_minimo = db.Column(db.Integer)       # informativo: pagar solo el mínimo arrastra saldo con intereses
    pago_total = db.Column(db.Integer)        # «pago total»: deuda completa de la tarjeta
    intereses = db.Column(db.Integer, nullable=False, default=0)
    comisiones = db.Column(db.Integer, nullable=False, default=0)
    cupo_utilizado = db.Column(db.Integer)    # tal como lo informa el banco
    cupo_disponible = db.Column(db.Integer)

    tarjeta = db.relationship("TarjetaCredito", backref=db.backref("estados", order_by="EstadoCuentaTarjeta.fecha_cierre"))

    @property
    def periodo(self) -> str:
        """Mes del corte, 'YYYY-MM'."""
        return f"{self.fecha_cierre.year:04d}-{self.fecha_cierre.month:02d}"

    @property
    def tiene_datos_reales(self) -> bool:
        return self.monto_facturado is not None


class IngresoProgramado(db.Model):
    """Ingreso recurrente (p. ej. sueldo). Cuenta como 'esperado' hasta que se marca recibido."""
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), nullable=False)
    monto = db.Column(db.Integer, nullable=False)
    dia = db.Column(db.Integer, nullable=False)  # con `ultimo_dia_habil` no se usa (queda en 31)
    ultimo_dia_habil = db.Column(db.Boolean, nullable=False, default=False)
    cuenta_id = db.Column(db.Integer, db.ForeignKey("cuenta.id"))
    categoria_id = db.Column(db.Integer, db.ForeignKey("categoria.id"))
    activo = db.Column(db.Boolean, nullable=False, default=True)

    cuenta = db.relationship("Cuenta")
    categoria = db.relationship("Categoria")

    def fecha_en(self, año: int, mes: int) -> date:
        """Fecha en que llega este ingreso en el mes dado."""
        return fechas.ultimo_dia_habil(año, mes) if self.ultimo_dia_habil else fechas.fecha_en_mes(año, mes, self.dia)

    @property
    def cuando(self) -> str:
        return "último día hábil" if self.ultimo_dia_habil else f"día {self.dia}"


class Credito(db.Model):
    """Crédito hipotecario o de consumo. Su cuota mensual se genera como gasto programado."""
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), nullable=False)
    tipo = db.Column(db.String(12), nullable=False)
    acreedor = db.Column(db.String(80))
    moneda = db.Column(db.String(3), nullable=False, default="CLP")
    cuota = db.Column(db.Integer, nullable=False)  # CLP, o diezmilésimas de UF si moneda == 'UF'
    dia_vencimiento = db.Column(db.Integer, nullable=False)
    cuotas_total = db.Column(db.Integer, nullable=False)
    cuotas_pagadas = db.Column(db.Integer, nullable=False, default=0)
    saldo = db.Column(db.Integer, nullable=False, default=0)  # CLP, lo actualiza el usuario desde su cartola
    tasa_interes_mensual = db.Column(db.Integer)  # centésimas de %; informativa
    cuenta_id = db.Column(db.Integer, db.ForeignKey("cuenta.id"))
    activo = db.Column(db.Boolean, nullable=False, default=True)
    gasto_programado_id = db.Column(db.Integer, db.ForeignKey("gasto_programado.id"))

    cuenta = db.relationship("Cuenta")
    gasto_programado = db.relationship("GastoProgramado", backref=db.backref("credito", uselist=False))

    @property
    def cuotas_restantes(self) -> int:
        return max(0, self.cuotas_total - self.cuotas_pagadas)


class Configuracion(db.Model):
    clave = db.Column(db.String(40), primary_key=True)
    valor = db.Column(db.String(200), nullable=False, default="")
