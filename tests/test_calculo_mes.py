"""El disponible del mes calculado desde la base de datos (consultas + programados)."""
from datetime import date

from app.db import db
from app.models import Credito, GastoProgramado, Movimiento
from app.services import ajustes, consultas, programados
from app.services.disponible import EntradaDisponible, calcular_disponible
from tests.conftest import HOY


def gasto(base, monto, fecha=date(2026, 10, 5), cuenta="principal", categoria="supermercado"):
    db.session.add(Movimiento(fecha=fecha, monto=monto, descripcion="x", tipo="gasto",
                              categoria_id=base[categoria].id, cuenta_id=base[cuenta].id))
    db.session.commit()


def fijo(base, nombre="Internet", monto=24_990, dia=10):
    gp = GastoProgramado(nombre=nombre, categoria_id=base["internet"].id, tipo="fijo", monto=monto,
                         dia_vencimiento=dia, cuenta_id=base["principal"].id)
    db.session.add(gp)
    db.session.commit()
    return gp


def resumen():
    programados.generar_instancias("2026-10")
    return consultas.resumen_mes(HOY)["resultado"]


def test_mes_sin_ingresos_aun_usa_el_sueldo_esperado(base):
    ajustes.guardar(ajustes.AHORRO_MENSUAL, 150_000)
    db.session.commit()
    gasto(base, 200_000)
    r = resumen()
    assert r.ingresos_total == 1_800_000          # esperado, aún no recibido
    assert r.disponible_real == 1_800_000 - 200_000 - 150_000
    assert r.dias_restantes == 13


def test_marcar_el_sueldo_como_recibido_no_cambia_el_disponible(base):
    antes = resumen()
    programados.registrar_ingreso_recibido(base["sueldo"], 1_800_000, date(2026, 10, 16), base["principal"].id)
    resumen_ = consultas.resumen_mes(HOY)
    assert resumen_["entrada"].ingresos_recibidos == 1_800_000
    assert resumen_["entrada"].ingresos_esperados == 0   # ya no se cuenta dos veces
    assert resumen_["resultado"].disponible_real == antes.disponible_real


def test_sueldo_recibido_distinto_al_esperado_ajusta_el_total(base):
    programados.registrar_ingreso_recibido(base["sueldo"], 1_750_000, date(2026, 10, 16), base["principal"].id)
    assert consultas.resumen_mes(HOY)["resultado"].ingresos_total == 1_750_000


def test_gasto_fijo_pendiente_es_comprometido(base):
    fijo(base)
    resultado = resumen()
    assert consultas.resumen_mes(HOY)["entrada"].comprometido_pendiente == 24_990
    assert resultado.disponible_real == 1_800_000 - 24_990


def test_gasto_fijo_ya_pagado_no_se_cuenta_dos_veces(base):
    fijo(base)
    sin_pagar = resumen()
    inst = programados.InstanciaGastoProgramado.query.one()
    programados.pagar_instancia(inst, 24_990, date(2026, 10, 10), base["principal"].id)
    e = consultas.resumen_mes(HOY)["entrada"]
    assert e.comprometido_pendiente == 0
    assert e.gastado_hasta_hoy == 24_990
    assert consultas.resumen_mes(HOY)["resultado"].disponible_real == sin_pagar.disponible_real


def test_pagar_un_monto_distinto_al_estimado_refleja_la_diferencia(base):
    fijo(base)
    sin_pagar = resumen()
    inst = programados.InstanciaGastoProgramado.query.one()
    programados.pagar_instancia(inst, 30_000, date(2026, 10, 10), base["principal"].id)
    assert consultas.resumen_mes(HOY)["resultado"].disponible_real == sin_pagar.disponible_real - 5_010
    assert inst.diferencia == 5_010


def test_deshacer_el_pago_vuelve_a_dejarlo_pendiente(base):
    fijo(base)
    sin_pagar = resumen()
    inst = programados.InstanciaGastoProgramado.query.one()
    programados.pagar_instancia(inst, 24_990, date(2026, 10, 10), base["principal"].id)
    programados.deshacer_pago(inst)
    assert inst.estado == "pendiente" and inst.movimiento_id is None
    assert Movimiento.query.count() == 0
    assert consultas.resumen_mes(HOY)["resultado"].disponible_real == sin_pagar.disponible_real


def test_transferencia_a_otra_cuenta_no_es_gasto_ni_ingreso_pero_se_descuenta_del_disponible(base):
    antes = resumen()
    db.session.add(Movimiento(fecha=date(2026, 10, 3), monto=300_000, descripcion="a ahorro", tipo="transferencia",
                              cuenta_id=base["principal"].id, cuenta_destino_id=base["ahorro"].id))
    db.session.commit()
    despues = resumen()
    assert despues.ingresos_total == antes.ingresos_total                    # no es ingreso
    assert consultas.resumen_mes(HOY)["entrada"].gastado_hasta_hoy == 0       # ni gasto
    assert despues.disponible_real == antes.disponible_real - 300_000        # pero ese dinero ya salió de la cuenta principal


def test_solo_cuentan_los_gastos_del_mes_en_curso(base):
    gasto(base, 100_000, fecha=date(2026, 9, 28))   # mes anterior
    gasto(base, 40_000, fecha=date(2026, 10, 2))
    assert consultas.resumen_mes(HOY)["entrada"].gastado_hasta_hoy == 40_000


def test_credito_en_uf_se_estima_con_el_valor_de_la_uf(base):
    ajustes.guardar(ajustes.VALOR_UF, 3_912_345)   # $39.123,45
    db.session.commit()
    credito = Credito(nombre="Hipotecario", tipo="hipotecario", moneda="UF", cuota=125_000, dia_vencimiento=5,
                      cuotas_total=240, cuotas_pagadas=36, saldo=38_000_000, cuenta_id=base["principal"].id)
    db.session.add(credito)
    db.session.flush()
    programados.sincronizar_gasto_de_credito(credito)
    db.session.commit()
    resumen()
    # 12,5 UF x 39.123,45 = 489.043,125 -> 489.043
    assert consultas.resumen_mes(HOY)["entrada"].comprometido_pendiente == 489_043


def test_cambiar_la_uf_actualiza_el_estimado_pendiente(base):
    ajustes.guardar(ajustes.VALOR_UF, 3_900_000)
    credito = Credito(nombre="Hipotecario", tipo="hipotecario", moneda="UF", cuota=100_000, dia_vencimiento=5,
                      cuotas_total=240, cuotas_pagadas=0, saldo=1, cuenta_id=base["principal"].id)
    db.session.add(credito)
    db.session.flush()
    programados.sincronizar_gasto_de_credito(credito)
    db.session.commit()
    resumen()
    assert consultas.resumen_mes(HOY)["entrada"].comprometido_pendiente == 390_000
    ajustes.guardar(ajustes.VALOR_UF, 4_000_000)
    db.session.commit()
    resumen()
    assert consultas.resumen_mes(HOY)["entrada"].comprometido_pendiente == 400_000


def test_ultimo_dia_habil_salta_fines_de_semana():
    from app.services import fechas
    assert fechas.ultimo_dia_habil(2026, 10) == date(2026, 10, 30)   # 31 es sábado
    assert fechas.ultimo_dia_habil(2026, 11) == date(2026, 11, 30)   # lunes
    assert fechas.ultimo_dia_habil(2026, 5) == date(2026, 5, 29)     # 31 es domingo


def test_proximo_ingreso_con_ultimo_dia_habil():
    from app.services import fechas
    habil = lambda a, m: fechas.ultimo_dia_habil(a, m)
    assert fechas.proximo_ingreso(date(2026, 10, 17), [habil]) == date(2026, 10, 30)
    assert fechas.proximo_ingreso(date(2026, 10, 30), [habil]) == date(2026, 11, 30)   # hoy ya es el día


def test_ingreso_variable_ultimo_dia_habil_desde_configuracion(client, base):
    from app.models import IngresoProgramado
    r = client.post("/configuracion/ingresos/guardar", data={
        "nombre": "Sueldo Andrea", "monto": "1.600.000", "ultimo_dia_habil": "1", "dia": "",
        "cuenta_id": base["principal"].id, "categoria_id": base["sueldo_cat"].id}, follow_redirects=True)
    assert r.status_code == 200
    ip = IngresoProgramado.query.filter_by(nombre="Sueldo Andrea").one()
    assert ip.ultimo_dia_habil and ip.cuando == "último día hábil"
    assert ip.fecha_en(2026, 10) == date(2026, 10, 30)
    assert client.get("/").status_code == 200


def test_disponible_con_lo_ya_recibido_no_cuenta_los_ingresos_esperados():
    e = EntradaDisponible(ingresos_recibidos=1_000_000, ingresos_esperados=1_500_000, gastado_hasta_hoy=200_000,
                          comprometido_pendiente=300_000, ahorro_planificado=0, hoy=date(2026, 10, 26),
                          proximo_ingreso=date(2026, 10, 30))
    r = calcular_disponible(e)
    assert r.disponible_real == 2_000_000 and r.disponible_por_dia == 500_000
    assert r.disponible_recibido == 500_000 and r.disponible_recibido_por_dia == 125_000
