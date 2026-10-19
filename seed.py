"""Datos de ejemplo para probar la aplicación.

Uso:
    python seed.py            # carga los datos si la base está vacía
    python seed.py --reset    # BORRA todo y vuelve a cargar los datos de ejemplo

Las cuentas, la tarjeta y el ingreso salen de CLAUDE.md. Los montos, créditos y movimientos son ficticios.
"""
import sys
from datetime import date, timedelta

from app import crear_app
from app.db import db
from app.models import (
    Categoria, Credito, Cuenta, IngresoProgramado, GastoProgramado, InstanciaGastoProgramado, Movimiento,
    TarjetaCredito,
)
from app.services import ajustes, fechas, programados, tarjetas, tarjetas_calculo as calc, uf

CUENTAS = [  # nombre, banco, tipo, saldo inicial
    ("Itaú Ronald P", "Itaú", "principal", 350_000),
    ("Itaú Ronald S", "Itaú", "ahorro", 1_200_000),
    ("Mercado Pago", "Mercado Pago", "ahorro", 85_000),
    ("Tenpo", "Tenpo", "ahorro", 42_000),
    ("Copec Pay", "Copec Pay", "ahorro", 15_000),
    ("Efectivo", "", "efectivo", 20_000),
]

CATEGORIAS_GASTO = [  # nombre, ícono, color, presupuesto sugerido
    ("Arriendo", "🏠", "#8b5cf6", 0), ("Supermercado", "🛒", "#16a34a", 250_000), ("Transporte", "🚌", "#0ea5e9", 60_000),
    ("Luz", "💡", "#eab308", 35_000), ("Agua", "🚰", "#06b6d4", 20_000), ("Gas", "🔥", "#f97316", 25_000),
    ("Internet", "🌐", "#6366f1", 25_000), ("Teléfono", "📱", "#14b8a6", 20_000), ("Salud", "🩺", "#ef4444", 50_000),
    ("Comida fuera", "🍔", "#f43f5e", 80_000), ("Ocio", "🎬", "#a855f7", 60_000), ("Educación", "📚", "#3b82f6", 0),
    ("Ropa", "👕", "#ec4899", 40_000), ("Hogar", "🛋️", "#84cc16", 30_000), ("Mascotas", "🐶", "#d97706", 25_000),
    ("Costos financieros", "🏦", "#64748b", 0), ("Otros gastos", "🧾", "#94a3b8", 40_000),
]
CATEGORIAS_INGRESO = [("Sueldo", "💼", "#16a34a"), ("Otros ingresos", "➕", "#0d9488")]


def cargar(hoy: date) -> None:
    cuentas = {}
    for nombre, banco, tipo, saldo in CUENTAS:
        cuentas[nombre] = Cuenta(nombre=nombre, banco=banco, tipo=tipo, saldo_inicial=saldo)
        db.session.add(cuentas[nombre])
    cats = {}
    for nombre, icono, color, presupuesto in CATEGORIAS_GASTO:
        cats[nombre] = Categoria(nombre=nombre, tipo="gasto", icono=icono, color=color,
                                 presupuesto_sugerido=presupuesto or None)
        db.session.add(cats[nombre])
    for nombre, icono, color in CATEGORIAS_INGRESO:
        cats[nombre] = Categoria(nombre=nombre, tipo="ingreso", icono=icono, color=color)
        db.session.add(cats[nombre])
    db.session.flush()
    principal = cuentas["Itaú Ronald P"]

    # parámetros (el valor de la UF es un ejemplo: actualízalo en Configuración → Parámetros)
    ajustes.guardar(ajustes.AHORRO_MENSUAL, 150_000)
    ajustes.guardar(ajustes.VALOR_UF, 3_912_345)
    ajustes.guardar(ajustes.VALOR_UF_FECHA, hoy.isoformat())

    sueldo = IngresoProgramado(nombre="Sueldo", monto=1_800_000, dia=30, cuenta_id=principal.id,
                               categoria_id=cats["Sueldo"].id)
    db.session.add(sueldo)
    tarjeta = TarjetaCredito(
        nombre="Itaú Mastercard", banco="Itaú", cupo_total=1_500_000, dia_cierre=20, dia_vencimiento=5,
        tasa_interes_mensual=210, cae_rotativo=2830, tasa_cuotas=190, cae_cuotas=2510, tasa_avance=240, cae_avance=3280,
        cupo_utilizado_inicial=180_000)  # tasas y CAE de ejemplo: reemplázalos por los de tu estado de cuenta
    db.session.add(tarjeta)

    for nombre, categoria, monto, dia in [("Internet hogar", "Internet", 24_990, 10), ("Plan celular", "Teléfono", 19_990, 15),
                                          ("Plan de salud", "Salud", 38_000, 5)]:
        db.session.add(GastoProgramado(nombre=nombre, categoria_id=cats[categoria].id, tipo="fijo", monto=monto,
                                       dia_vencimiento=dia, cuenta_id=principal.id))
    db.session.add(GastoProgramado(nombre="Luz", categoria_id=cats["Luz"].id, tipo="variable_recurrente", monto=32_000,
                                   dia_vencimiento=25, cuenta_id=principal.id))  # estimado inicial: luego promedia lo pagado

    # créditos ficticios (los reales los ingresas tú en Configuración → Créditos)
    hipotecario = Credito(nombre="Crédito hipotecario", tipo="hipotecario", acreedor="Itaú", moneda="UF",
                          cuota=uf.texto_a_entero("12,5", uf.DECIMALES_UF), dia_vencimiento=5, cuotas_total=240,
                          cuotas_pagadas=36, saldo=38_000_000, cuenta_id=principal.id)
    consumo = Credito(nombre="Crédito de consumo", tipo="consumo", acreedor="Itaú", moneda="CLP", cuota=185_000,
                      dia_vencimiento=10, cuotas_total=36, cuotas_pagadas=10, saldo=4_800_000, cuenta_id=principal.id)
    db.session.add_all([hipotecario, consumo])
    db.session.flush()
    for credito in (hipotecario, consumo):
        programados.sincronizar_gasto_de_credito(credito)
    db.session.commit()

    # --- movimientos del mes anterior (historial) ---
    año_ant, mes_ant = (hoy.year - 1, 12) if hoy.month == 1 else (hoy.year, hoy.month - 1)
    db.session.add(Movimiento(fecha=fechas.fecha_en_mes(año_ant, mes_ant, 30), monto=1_800_000, descripcion="Sueldo",
                              tipo="ingreso", categoria_id=cats["Sueldo"].id, cuenta_id=principal.id,
                              ingreso_programado_id=sueldo.id))
    for dia, categoria, monto, descripcion in [(3, "Supermercado", 98_500, "Compra del mes"), (8, "Luz", 31_200, "Boleta de luz"),
                                               (12, "Comida fuera", 42_000, "Salidas"), (20, "Transporte", 48_000, "Bencina")]:
        db.session.add(Movimiento(fecha=fechas.fecha_en_mes(año_ant, mes_ant, dia), monto=monto, descripcion=descripcion,
                                  tipo="gasto", categoria_id=cats[categoria].id, cuenta_id=principal.id))

    # --- movimientos del mes en curso (nunca después de hoy) ---
    def dia(n: int) -> date:
        return date(hoy.year, hoy.month, min(n, hoy.day))

    for n, categoria, monto, descripcion, cuenta in [
        (2, "Supermercado", 45_890, "Lider", principal), (3, "Transporte", 10_000, "Carga Bip", principal),
        (6, "Comida fuera", 18_500, "Almuerzo", principal), (7, "Supermercado", 8_000, "Feria", cuentas["Efectivo"]),
        (9, "Supermercado", 62_340, "Jumbo", principal), (12, "Ocio", 25_000, "Cine y salida", principal),
        (14, "Transporte", 35_000, "Bencina", principal), (15, "Salud", 12_800, "Farmacia", principal),
    ]:
        db.session.add(Movimiento(fecha=dia(n), monto=monto, descripcion=descripcion, tipo="gasto",
                                  categoria_id=cats[categoria].id, cuenta_id=cuenta.id))
    for n, destino, monto in [(1, "Itaú Ronald S", 100_000), (2, "Efectivo", 30_000)]:
        db.session.add(Movimiento(fecha=dia(n), monto=monto, tipo="transferencia",
                                  descripcion=f"Transferencia a {destino}", cuenta_id=principal.id,
                                  cuenta_destino_id=cuentas[destino].id))
    db.session.commit()

    # --- tarjeta: periodos (anterior, en curso y siguiente), compras, un estado real y su pago ---
    actual = calc.periodo_desde_dias(hoy, 20, 5)
    previo, siguiente = calc.desplazar_periodo(actual, -1), calc.desplazar_periodo(actual, 1)
    estados = {p.hasta: tarjetas.guardar_periodo(tarjeta, p.desde, p.hasta, p.pagar_hasta) for p in (previo, actual, siguiente)}
    compra_previa = previo.hasta - timedelta(days=5)
    for fecha, descripcion, categoria, monto, cuotas, valor in [
        (compra_previa, "Notebook", "Hogar", 600_000, 6, 100_000),
        (compra_previa, "Supermercado del mes", "Supermercado", 140_000, 1, 0),
        (max(previo.hasta + timedelta(days=1), min(hoy, dia(8))), "Zapatillas", "Ropa", 89_990, 3, 29_997),
        (max(previo.hasta + timedelta(days=1), min(hoy, dia(11))), "Cena", "Comida fuera", 45_000, 1, 0),
    ]:
        tarjetas.registrar_compra(tarjeta, fecha, descripcion, cats[categoria], monto, cuotas, valor)
    estado_previo = estados[previo.hasta]
    tarjetas.guardar_datos_reales(estado_previo, 245_300, 36_800, 610_000, 0, 0, 610_000, 890_000)
    tarjetas.registrar_pago(tarjeta, principal, 245_300, min(hoy, previo.pagar_hasta), estado_previo, hoy)

    # --- gastos programados del mes: los que ya vencieron se dejan pagados ---
    mes = fechas.mes_clave(hoy)
    programados.generar_instancias(mes)
    for inst in InstanciaGastoProgramado.query.filter_by(mes=mes).all():
        if inst.fecha_vencimiento < hoy and inst.gasto_programado.nombre in ("Plan de salud", "Crédito hipotecario"):
            programados.pagar_instancia(inst, inst.monto_estimado, inst.fecha_vencimiento, principal.id)


def main() -> None:
    reiniciar = "--reset" in sys.argv
    app = crear_app()
    with app.app_context():
        if reiniciar:
            db.drop_all()
            db.create_all()
        elif Cuenta.query.first() is not None:
            print("La base ya tiene datos. Usa `python seed.py --reset` para borrarla y recargar los datos de ejemplo.")
            return
        cargar(date.today())
        print("Datos de ejemplo cargados en data/finanzas.db")


if __name__ == "__main__":
    main()
