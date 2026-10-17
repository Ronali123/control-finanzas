"""Modelos SQLAlchemy. Todos los montos en CLP son enteros (nunca float)."""
from datetime import date

from .db import db
from .services import fechas

TIPOS_CUENTA = ("principal", "ahorro", "efectivo")
TIPOS_CATEGORIA = ("ingreso", "gasto")
TIPOS_MOVIMIENTO = ("ingreso", "gasto", "transferencia", "pago_tarjeta")  # pago_tarjeta: reservado (Fase 3)
TIPOS_GASTO_PROGRAMADO = ("fijo", "variable_recurrente")  # variable_recurrente: Fase 2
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
    icono = db.Column(db.String(8), nullable=False, default="🏷️")
    presupuesto_sugerido = db.Column(db.Integer)
    activa = db.Column(db.Boolean, nullable=False, default=True)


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
    tarjeta_id = db.Column(db.Integer, db.ForeignKey("tarjeta_credito.id"))  # reservado (Fase 3)
    # si el ingreso viene de un ingreso recurrente marcado como recibido
    ingreso_programado_id = db.Column(db.Integer, db.ForeignKey("ingreso_programado.id"))
    notas = db.Column(db.Text)
    etiquetas = db.Column(db.String(200))

    categoria = db.relationship("Categoria")
    cuenta = db.relationship("Cuenta", foreign_keys=[cuenta_id])
    cuenta_destino = db.relationship("Cuenta", foreign_keys=[cuenta_destino_id])


class GastoProgramado(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), nullable=False)
    categoria_id = db.Column(db.Integer, db.ForeignKey("categoria.id"))
    tipo = db.Column(db.String(20), nullable=False, default="fijo")
    monto = db.Column(db.Integer, nullable=False)  # monto fijo, o estimado manual en variables
    dia_vencimiento = db.Column(db.Integer, nullable=False, default=1)
    cuenta_id = db.Column(db.Integer, db.ForeignKey("cuenta.id"))  # medio de pago
    activo = db.Column(db.Boolean, nullable=False, default=True)

    categoria = db.relationship("Categoria")
    cuenta = db.relationship("Cuenta")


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
    """Fase 1: solo la ficha (CRUD). Compras y estados de cuenta llegan en la Fase 3."""
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), nullable=False)
    banco = db.Column(db.String(80))
    cupo_total = db.Column(db.Integer, nullable=False, default=0)
    dia_cierre = db.Column(db.Integer)
    dia_vencimiento = db.Column(db.Integer)
    tasa_interes_mensual = db.Column(db.Integer)  # centésimas de % (2,10 % -> 210); informativa
    activa = db.Column(db.Boolean, nullable=False, default=True)


class IngresoProgramado(db.Model):
    """Ingreso recurrente (p. ej. sueldo). Cuenta como 'esperado' hasta que se marca recibido."""
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), nullable=False)
    monto = db.Column(db.Integer, nullable=False)
    dia = db.Column(db.Integer, nullable=False)
    cuenta_id = db.Column(db.Integer, db.ForeignKey("cuenta.id"))
    categoria_id = db.Column(db.Integer, db.ForeignKey("categoria.id"))
    activo = db.Column(db.Boolean, nullable=False, default=True)

    cuenta = db.relationship("Cuenta")
    categoria = db.relationship("Categoria")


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
