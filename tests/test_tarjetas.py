"""Tarjetas con base de datos: compras, disponible sin doble conteo, pagos, saldo arrastrado, avances y estados."""
from datetime import date

import pytest

from app.db import db
from app.models import Categoria, CompraTarjeta, EstadoCuentaTarjeta, Movimiento, TarjetaCredito
from app.services import consultas, tarjetas
from app.services.programados import ErrorNegocio
from app.services.saldos import saldos_de_cuentas
from tests.conftest import HOY   # 2026-10-17


@pytest.fixture
def tarjeta(base):
    """Tarjeta con tres periodos reales: sep (cerrado), oct (en curso) y nov (próximo)."""
    t = TarjetaCredito(nombre="Mastercard", banco="Itaú", cupo_total=1_500_000, tasa_interes_mensual=210)
    db.session.add(t)
    db.session.commit()
    for desde, hasta, pagar in [(date(2026, 8, 21), date(2026, 9, 20), date(2026, 10, 5)),
                                (date(2026, 9, 21), date(2026, 10, 20), date(2026, 11, 5)),
                                (date(2026, 10, 21), date(2026, 11, 20), date(2026, 12, 5))]:
        tarjetas.guardar_periodo(t, desde, hasta, pagar)
    return t


def estado(tarjeta, mes_corte):
    return next(e for e in tarjeta.estados if e.fecha_cierre.month == mes_corte)


def comprar(tarjeta, base, monto, fecha=date(2026, 10, 10), cuotas=1, valor_cuota=0, con_interes=False, desc="Compra"):
    return tarjetas.registrar_compra(tarjeta, fecha, desc, base["supermercado"], monto, cuotas, valor_cuota, con_interes)


def disponible():
    return consultas.resumen_mes(HOY)["resultado"].disponible_real


def fila(tarjeta, periodo_id):
    return next(f for f in tarjetas.resumen_tarjeta(tarjeta, HOY).filas if f.periodo.id == periodo_id)


# --- compras ----------------------------------------------------------------------------------

def test_compra_al_contado_es_gasto_el_dia_de_la_compra_y_baja_el_disponible(tarjeta, base):
    antes = disponible()
    saldos_antes = saldos_de_cuentas()
    r = comprar(tarjeta, base, 90_000)
    mov = Movimiento.query.one()
    assert (mov.tipo, mov.monto, mov.tarjeta_id, mov.cuenta_id, mov.fecha) == ("gasto", 90_000, tarjeta.id, None, date(2026, 10, 10))
    assert disponible() == antes - 90_000
    assert saldos_de_cuentas() == saldos_antes          # comprar con tarjeta no mueve ninguna cuenta
    assert r.primer_cargo.periodo.hasta == date(2026, 10, 20)
    assert r.primer_cargo.periodo.pagar_hasta == date(2026, 11, 5)


def test_compra_en_cuotas_solo_cuenta_la_primera_cuota_hoy(tarjeta, base):
    antes = disponible()
    comprar(tarjeta, base, 120_000, cuotas=3, valor_cuota=40_000)
    mov = Movimiento.query.one()
    assert mov.monto == 40_000 and "cuota 1/3" in mov.descripcion
    assert disponible() == antes - 40_000


def test_cuotas_siguientes_son_por_pagar_en_el_mes_en_que_se_facturan(tarjeta, base):
    comprar(tarjeta, base, 120_000, cuotas=3, valor_cuota=40_000)
    octubre = tarjetas.tarjetas_del_mes("2026-10", HOY)
    assert (octubre.cargos, octubre.por_pagar, octubre.pagado) == (40_000, 40_000, 0)      # la 1.ª cuota
    antes_del_corte = tarjetas.tarjetas_del_mes("2026-11", date(2026, 11, 10))
    assert (antes_del_corte.cargos, antes_del_corte.por_pagar) == (40_000, 40_000)         # cuota 2, aún sin facturar
    assert antes_del_corte.por_categoria == {}                                             # todavía no entra a la torta
    despues = tarjetas.tarjetas_del_mes("2026-11", date(2026, 11, 25))
    assert (despues.cargos, despues.por_pagar) == (40_000, 40_000)
    assert despues.por_categoria == {base["supermercado"].id: 40_000}                      # ya facturada: aparece por categoría

def test_compra_despues_del_corte_se_factura_en_el_periodo_siguiente(tarjeta, base):
    r = comprar(tarjeta, base, 50_000, fecha=date(2026, 10, 21))
    assert r.primer_cargo.periodo.hasta == date(2026, 11, 20)


def test_compra_con_interes_separa_el_interes_en_costos_financieros(tarjeta, base):
    comprar(tarjeta, base, 100_000, cuotas=4, valor_cuota=28_000, con_interes=True)
    movs = Movimiento.query.order_by(Movimiento.monto.desc()).all()
    assert [(m.monto, m.categoria.nombre) for m in movs] == [(25_000, "Supermercado"), (3_000, "Costos financieros")]
    noviembre = tarjetas.tarjetas_del_mes("2026-11", date(2026, 11, 25))
    costos = Categoria.query.filter_by(nombre="Costos financieros").one()
    assert noviembre.cargos == 28_000
    assert noviembre.por_categoria == {base["supermercado"].id: 25_000, costos.id: 3_000}


def test_si_las_cuotas_suman_mas_que_el_precio_se_detecta_el_interes(tarjeta, base):
    r = comprar(tarjeta, base, 100_000, cuotas=4, valor_cuota=28_000, con_interes=False)
    assert r.compra.con_interes is True


def test_cuotas_iguales_sin_interes_no_se_marcan_con_interes(tarjeta, base):
    assert comprar(tarjeta, base, 120_000, cuotas=3, valor_cuota=40_000).compra.con_interes is False


def test_validaciones_de_compra(tarjeta, base):
    with pytest.raises(ErrorNegocio):
        comprar(tarjeta, base, 0)
    with pytest.raises(ErrorNegocio):
        comprar(tarjeta, base, 100_000, cuotas=0)
    with pytest.raises(ErrorNegocio):
        comprar(tarjeta, base, 100_000, cuotas=61, valor_cuota=2_000)
    with pytest.raises(ErrorNegocio):
        comprar(tarjeta, base, 100_000, cuotas=3, valor_cuota=0)
    assert CompraTarjeta.query.count() == 0


def test_eliminar_la_compra_borra_sus_movimientos(tarjeta, base):
    antes = disponible()
    compra = comprar(tarjeta, base, 100_000, cuotas=4, valor_cuota=28_000, con_interes=True).compra
    tarjetas.eliminar_compra(compra)
    assert Movimiento.query.count() == 0 and CompraTarjeta.query.count() == 0
    assert disponible() == antes


def test_compra_sin_periodos_ni_dia_de_cierre_avisa_que_faltan_fechas(base):
    t = TarjetaCredito(nombre="Sin fechas", cupo_total=500_000)
    db.session.add(t)
    db.session.commit()
    r = comprar(t, base, 30_000)
    assert r.primer_cargo is None
    assert tarjetas.resumen_tarjeta(t, HOY).sin_periodos is True


def test_periodo_no_cargado_se_estima_y_se_marca(tarjeta, base):
    r = comprar(tarjeta, base, 40_000, fecha=date(2026, 12, 5))
    assert r.primer_cargo.periodo.estimado is True
    assert r.primer_cargo.periodo.hasta == date(2026, 12, 20)


# --- estimación del facturado y comparación con el real -----------------------------------------

def test_facturado_estimado_suma_lo_registrado_y_se_compara_con_el_real(tarjeta, base):
    comprar(tarjeta, base, 150_000, fecha=date(2026, 9, 10))
    sep = estado(tarjeta, 9)
    assert fila(tarjeta, sep.id).estimacion.total == 150_000
    assert fila(tarjeta, sep.id).diferencia is None                    # aún sin datos reales
    tarjetas.guardar_datos_reales(sep, 200_000, 40_000, 650_000, 0, 0, None, None)
    f = fila(tarjeta, sep.id)
    assert f.facturado_usado == 200_000 and f.diferencia == 50_000      # el banco facturó $50.000 más de lo estimado


def test_lo_que_no_se_paga_del_estado_anterior_pasa_a_rotativo_con_interes_aproximado(tarjeta, base):
    sep = estado(tarjeta, 9)
    tarjetas.guardar_datos_reales(sep, 200_000, 40_000, 650_000, 0, 0, None, None)
    tarjetas.registrar_pago(tarjeta, base["principal"], 120_000, date(2026, 10, 4), sep, HOY)
    oct_ = fila(tarjeta, estado(tarjeta, 10).id)
    assert oct_.estimacion.saldo_arrastrado == 80_000
    assert oct_.estimacion.interes_rotativo == 1_680                    # 80.000 x 2,10 %
    assert fila(tarjeta, sep.id).vencido is True


def test_si_el_estado_anterior_se_pago_completo_no_hay_saldo_arrastrado(tarjeta, base):
    sep = estado(tarjeta, 9)
    tarjetas.guardar_datos_reales(sep, 200_000, 40_000, 650_000, 0, 0, None, None)
    tarjetas.registrar_pago(tarjeta, base["principal"], 200_000, date(2026, 10, 4), sep, HOY)
    oct_ = fila(tarjeta, estado(tarjeta, 10).id)
    assert oct_.estimacion.saldo_arrastrado == 0 and oct_.estimacion.interes_rotativo == 0
    assert fila(tarjeta, sep.id).pendiente == 0


def test_el_saldo_no_se_arrastra_mientras_no_vence_el_plazo_de_pago(tarjeta, base):
    oct_ = estado(tarjeta, 10)   # pagar hasta el 5/11: aún se puede pagar sin intereses
    tarjetas.guardar_datos_reales(oct_, 300_000, None, None, 0, 0, None, None)
    assert fila(tarjeta, estado(tarjeta, 11).id).estimacion.saldo_arrastrado == 0


def test_pagar_menos_que_el_facturado_avisa_cuanto_queda_con_interes(tarjeta, base):
    sep = estado(tarjeta, 9)
    tarjetas.guardar_datos_reales(sep, 200_000, 40_000, None, 0, 0, None, None)
    r = tarjetas.registrar_pago(tarjeta, base["principal"], 40_000, date(2026, 10, 4), sep, HOY)   # solo el mínimo
    assert r.es_menos_que_facturado is True
    assert r.pendiente == 160_000 and r.interes_aprox == 3_360


def test_pagar_el_facturado_completo_no_deja_pendiente(tarjeta, base):
    sep = estado(tarjeta, 9)
    tarjetas.guardar_datos_reales(sep, 200_000, 40_000, None, 0, 0, None, None)
    r = tarjetas.registrar_pago(tarjeta, base["principal"], 200_000, date(2026, 10, 4), sep, HOY)
    assert r.es_menos_que_facturado is False and r.pendiente == 0


# --- pagos ------------------------------------------------------------------------------------

def test_el_pago_de_la_tarjeta_baja_la_cuenta_pero_no_es_gasto(tarjeta, base):
    comprar(tarjeta, base, 90_000, fecha=date(2026, 9, 10))
    antes = disponible()
    saldo_antes = saldos_de_cuentas()[base["principal"].id]
    tarjetas.registrar_pago(tarjeta, base["principal"], 90_000, date(2026, 10, 4), estado(tarjeta, 9), HOY)
    assert disponible() == antes                                         # no es gasto: ya se contó al comprar
    assert saldos_de_cuentas()[base["principal"].id] == saldo_antes - 90_000
    assert consultas.resumen_mes(HOY)["entrada"].gastado_hasta_hoy == 0  # septiembre no entra en octubre


def test_monto_de_pago_invalido(tarjeta, base):
    with pytest.raises(ErrorNegocio):
        tarjetas.registrar_pago(tarjeta, base["principal"], 0, HOY, None, HOY)


# --- avances ----------------------------------------------------------------------------------

def test_avance_deposita_dinero_sin_ser_ingreso_ni_gasto(tarjeta, base):
    antes = disponible()
    saldo_antes = saldos_de_cuentas()[base["ahorro"].id]
    tarjetas.registrar_avance(tarjeta, date(2026, 10, 10), 100_000, base["ahorro"], 2, 52_000)
    assert saldos_de_cuentas()[base["ahorro"].id] == saldo_antes + 100_000
    e = consultas.resumen_mes(HOY)["entrada"]
    assert e.ingresos_recibidos == 0 and e.gastado_hasta_hoy == 0         # ni ingreso ni gasto
    assert Movimiento.query.one().tipo == "avance"
    assert disponible() == antes - 52_000                                 # pero su cuota del mes sí es comprometido


def test_cuotas_del_avance_aparecen_en_el_facturado_estimado(tarjeta, base):
    tarjetas.registrar_avance(tarjeta, date(2026, 10, 10), 100_000, base["ahorro"], 2, 52_000)
    assert fila(tarjeta, estado(tarjeta, 10).id).estimacion.avances == 52_000
    assert fila(tarjeta, estado(tarjeta, 11).id).estimacion.avances == 52_000


# --- estados de cuenta ------------------------------------------------------------------------

def test_intereses_y_comisiones_del_estado_son_gasto_en_costos_financieros(tarjeta, base):
    sep = estado(tarjeta, 9)
    tarjetas.guardar_datos_reales(sep, 200_000, 40_000, 650_000, 3_000, 1_500, 700_000, 800_000)
    mov = Movimiento.query.filter_by(estado_cuenta_id=sep.id).one()
    assert (mov.tipo, mov.monto, mov.categoria.nombre, mov.fecha) == ("gasto", 4_500, "Costos financieros", date(2026, 9, 20))
    tarjetas.guardar_datos_reales(sep, 200_000, 40_000, 650_000, 2_000, 0, None, None)   # corregir: no duplica
    assert Movimiento.query.filter_by(estado_cuenta_id=sep.id).one().monto == 2_000
    tarjetas.guardar_datos_reales(sep, 200_000, 40_000, 650_000, 0, 0, None, None)
    assert Movimiento.query.filter_by(estado_cuenta_id=sep.id).count() == 0


def test_borrar_datos_reales_quita_tambien_los_costos(tarjeta, base):
    sep = estado(tarjeta, 9)
    tarjetas.guardar_datos_reales(sep, 200_000, 40_000, None, 3_000, 0, None, None)
    tarjetas.borrar_datos_reales(sep)
    assert sep.monto_facturado is None and Movimiento.query.count() == 0


def test_el_pago_minimo_no_puede_superar_el_facturado(tarjeta):
    with pytest.raises(ErrorNegocio, match="mínimo"):
        tarjetas.guardar_datos_reales(estado(tarjeta, 9), 100_000, 150_000, None, 0, 0, None, None)


def test_cupo_estimado_y_el_informado_por_el_banco(tarjeta, base):
    tarjeta.cupo_utilizado_inicial = 300_000
    db.session.commit()
    comprar(tarjeta, base, 200_000)
    tarjetas.registrar_pago(tarjeta, base["principal"], 100_000, HOY, None, HOY)
    cupo = tarjetas.resumen_cupo(tarjeta)
    assert cupo["utilizado_estimado"] == 400_000 and cupo["disponible_estimado"] == 1_100_000
    assert cupo["utilizado_banco"] is None
    tarjetas.guardar_datos_reales(estado(tarjeta, 9), 100_000, None, None, 0, 0, 350_000, 1_150_000)
    cupo = tarjetas.resumen_cupo(tarjeta)
    assert (cupo["utilizado_banco"], cupo["disponible_banco"]) == (350_000, 1_150_000)


def test_aviso_si_la_compra_supera_el_cupo_disponible(tarjeta, base):
    tarjeta.cupo_total = 1_000_000
    tarjeta.cupo_utilizado_inicial = 300_000
    db.session.commit()
    assert comprar(tarjeta, base, 600_000).excede_cupo is False
    assert comprar(tarjeta, base, 800_000).excede_cupo is True


# --- periodos ---------------------------------------------------------------------------------

def test_validaciones_de_periodo(tarjeta):
    with pytest.raises(ErrorNegocio, match="posterior"):
        tarjetas.guardar_periodo(tarjeta, date(2026, 12, 31), date(2026, 12, 1), date(2027, 1, 5))
    with pytest.raises(ErrorNegocio, match="anterior"):
        tarjetas.guardar_periodo(tarjeta, date(2026, 11, 21), date(2026, 12, 20), date(2026, 12, 1))
    with pytest.raises(ErrorNegocio, match="solapa"):
        tarjetas.guardar_periodo(tarjeta, date(2026, 10, 1), date(2026, 10, 31), date(2026, 11, 10))
    assert EstadoCuentaTarjeta.query.count() == 3


def test_corregir_las_fechas_de_un_periodo_mueve_las_compras(tarjeta, base):
    comprar(tarjeta, base, 50_000, fecha=date(2026, 10, 19))
    assert fila(tarjeta, estado(tarjeta, 10).id).estimacion.cargos == 50_000
    # el banco movió el corte al 18/10: la compra del 19 pasa al periodo siguiente
    tarjetas.guardar_periodo(tarjeta, date(2026, 9, 21), date(2026, 10, 18), date(2026, 11, 5), estado(tarjeta, 10))
    assert fila(tarjeta, estado(tarjeta, 10).id).estimacion.cargos == 0
    assert fila(tarjeta, estado(tarjeta, 11).id).estimacion.cargos == 50_000


def test_eliminar_un_periodo_conserva_sus_pagos(tarjeta, base):
    sep = estado(tarjeta, 9)
    tarjetas.guardar_datos_reales(sep, 200_000, None, None, 3_000, 0, None, None)
    tarjetas.registrar_pago(tarjeta, base["principal"], 50_000, date(2026, 10, 4), sep, HOY)
    tarjetas.eliminar_periodo(sep)
    pagos = Movimiento.query.filter_by(tipo="pago_tarjeta").all()
    assert len(pagos) == 1 and pagos[0].estado_cuenta_id is None
    assert Movimiento.query.filter_by(tipo="gasto").count() == 0           # los costos del estado se fueron con él


# --- resumen y vencimientos -------------------------------------------------------------------

def test_total_para_no_pagar_intereses_suma_lo_cerrado_y_lo_del_periodo_en_curso(tarjeta, base):
    sep = estado(tarjeta, 9)
    tarjetas.guardar_datos_reales(sep, 200_000, 40_000, None, 0, 0, None, None)
    comprar(tarjeta, base, 90_000)                                         # periodo en curso (oct)
    r = tarjetas.resumen_tarjeta(tarjeta, HOY)
    assert r.por_pagar_cerrados == 200_000
    assert r.acumulado_en_curso == 90_000
    assert r.total_sin_intereses == 290_000
    assert r.proximo_pago.periodo.id == sep.id


def test_el_pago_de_un_estado_cerrado_aparece_en_proximos_vencimientos(tarjeta, base):
    sep = estado(tarjeta, 9)
    tarjetas.guardar_datos_reales(sep, 200_000, 40_000, None, 0, 0, None, None)
    resumen = tarjetas.resumen_tarjeta(tarjeta, HOY)
    items = [i for i in consultas.proximos_vencimientos(HOY, resumenes_tarjetas=[resumen]) if "tarjeta" in i["nombre"].lower()]
    assert len(items) == 1
    assert items[0]["monto"] == 200_000 and items[0]["vencido"] is True and items[0]["estimado"] is False


def test_hay_que_cargar_el_periodo_del_proximo_mes_solo_si_falta(tarjeta):
    assert tarjetas.resumen_tarjeta(tarjeta, HOY).falta_proximo is False    # nov ya está cargado
    tarjetas.eliminar_periodo(estado(tarjeta, 11))
    assert tarjetas.resumen_tarjeta(tarjeta, HOY).falta_proximo is True


def test_proyeccion_de_cuotas_a_12_meses(tarjeta, base):
    comprar(tarjeta, base, 120_000, cuotas=3, valor_cuota=40_000, desc="TV")
    comprar(tarjeta, base, 50_000, desc="Contado")                          # el contado no es una cuota
    meses = {f["mes"]: f for f in tarjetas.resumen_tarjeta(tarjeta, HOY).proyeccion}
    assert sorted(meses) == ["2026-10", "2026-11", "2026-12"]
    assert all(f["total"] == 40_000 for f in meses.values())
    assert meses["2026-12"]["estimado"] is True and meses["2026-11"]["estimado"] is False


def test_disponible_no_cuenta_dos_veces_una_compra_en_cuotas(tarjeta, base):
    """Octubre: solo la 1.ª cuota. La 2.ª recién pesa en noviembre, cuando se factura."""
    antes = disponible()
    comprar(tarjeta, base, 300_000, cuotas=3, valor_cuota=100_000)
    assert disponible() == antes - 100_000


# --- «Gastado» es dinero que salió; lo comprado con tarjeta queda «por pagar» -------------------------

def entrada():
    return consultas.resumen_mes(HOY)["entrada"]


def test_comprar_con_tarjeta_no_es_dinero_que_salio_pero_baja_el_disponible(tarjeta, base):
    antes = disponible()
    comprar(tarjeta, base, 50_000, fecha=HOY)
    assert entrada().gastado_hasta_hoy == 0                  # el dinero no ha salido de ninguna cuenta
    assert entrada().comprometido_pendiente == 50_000        # queda «por pagar con tarjeta»
    assert disponible() == antes - 50_000                    # y el disponible lo protege
    assert consultas.resumen_mes(HOY)["tarjetas"].por_pagar == 50_000


def test_al_pagar_la_tarjeta_el_monto_pasa_de_por_pagar_a_gastado_sin_cambiar_el_disponible(tarjeta, base):
    comprar(tarjeta, base, 50_000, fecha=HOY)
    despues_de_comprar = disponible()
    tarjetas.registrar_pago(tarjeta, base["principal"], 50_000, HOY, None, HOY)
    assert (entrada().gastado_hasta_hoy, entrada().comprometido_pendiente) == (50_000, 0)
    assert disponible() == despues_de_comprar
    assert saldos_de_cuentas()[base["principal"].id] == 500_000 - 50_000       # ahora sí salió de la cuenta


def test_pago_parcial_mueve_solo_lo_pagado(tarjeta, base):
    comprar(tarjeta, base, 50_000, fecha=HOY)
    despues_de_comprar = disponible()
    tarjetas.registrar_pago(tarjeta, base["principal"], 30_000, HOY, None, HOY)
    assert (entrada().gastado_hasta_hoy, entrada().comprometido_pendiente) == (30_000, 20_000)
    assert disponible() == despues_de_comprar


def test_pagar_en_el_mes_siguiente_lo_comprado_antes_no_vuelve_a_bajar_el_disponible(tarjeta, base):
    """Se compró en septiembre (ya descontado entonces) y se paga en octubre: octubre no se entera."""
    comprar(tarjeta, base, 90_000, fecha=date(2026, 9, 10))
    antes = disponible()
    tarjetas.registrar_pago(tarjeta, base["principal"], 90_000, date(2026, 10, 4), None, HOY)
    assert disponible() == antes and entrada().gastado_hasta_hoy == 0
    assert consultas.resumen_mes(HOY)["tarjetas"].liberado == 90_000


def test_pagar_la_deuda_que_ya_tenias_antes_de_usar_la_app_si_baja_el_disponible(tarjeta, base):
    tarjeta.cupo_utilizado_inicial = 180_000
    db.session.commit()
    antes = disponible()
    tarjetas.registrar_pago(tarjeta, base["principal"], 100_000, HOY, None, HOY)
    assert disponible() == antes - 100_000                   # es plata que no estaba descontada en ningún mes
    assert entrada().gastado_hasta_hoy == 100_000


def test_la_torta_por_categoria_sigue_mostrando_las_compras_con_tarjeta(tarjeta, base):
    comprar(tarjeta, base, 50_000, fecha=HOY)
    por_categoria = consultas.gastos_por_categoria(date(2026, 10, 1), HOY)
    assert (por_categoria[0]["nombre"], por_categoria[0]["total"]) == ("Supermercado", 50_000)
    assert entrada().gastado_hasta_hoy == 0                  # aunque «Gastado» no lo cuente


def test_un_gasto_pagado_con_una_cuenta_sigue_siendo_dinero_que_salio(tarjeta, base):
    db.session.add(Movimiento(fecha=HOY, monto=20_000, descripcion="Pan", tipo="gasto",
                              categoria_id=base["supermercado"].id, cuenta_id=base["principal"].id))
    db.session.commit()
    assert entrada().gastado_hasta_hoy == 20_000 and entrada().comprometido_pendiente == 0


def test_el_dashboard_explica_el_por_pagar_con_tarjeta(client, base, tarjeta):
    comprar(tarjeta, base, 50_000, fecha=HOY)
    html = client.get("/").get_data(as_text=True)
    assert "por pagar con tarjeta" in html and "Dinero que ya salió" in html


def test_con_deuda_inicial_pagar_una_compra_registrada_no_baja_el_disponible_dos_veces(tarjeta, base):
    """Caso real: cupo utilizado inicial alto + una compra registrada que se paga antes del corte."""
    tarjeta.cupo_utilizado_inicial = 759_209
    db.session.commit()
    comprar(tarjeta, base, 50_000, fecha=HOY)
    despues_de_comprar = disponible()
    tarjetas.registrar_pago(tarjeta, base["principal"], 50_000, HOY, None, HOY)
    assert disponible() == despues_de_comprar                  # el pago solo mueve «por pagar» a «gastado»
    assert (entrada().gastado_hasta_hoy, entrada().comprometido_pendiente) == (50_000, 0)


def test_con_deuda_inicial_lo_que_sobra_del_pago_si_baja_el_disponible(tarjeta, base):
    tarjeta.cupo_utilizado_inicial = 759_209
    db.session.commit()
    comprar(tarjeta, base, 50_000, fecha=HOY)
    despues_de_comprar = disponible()
    tarjetas.registrar_pago(tarjeta, base["principal"], 150_000, HOY, None, HOY)   # 50.000 de la compra + 100.000 de deuda vieja
    assert disponible() == despues_de_comprar - 100_000


def test_un_pago_hecho_antes_de_la_compra_no_la_cubre(tarjeta, base):
    """Caso real: hoy se pagó deuda vieja (sin compras registradas) y después se compra. La compra queda por pagar."""
    tarjetas.registrar_pago(tarjeta, base["principal"], 50_000, HOY, None, HOY)
    antes = disponible()
    comprar(tarjeta, base, 50_000, fecha=HOY)
    assert disponible() == antes - 50_000
    assert consultas.resumen_mes(HOY)["tarjetas"].por_pagar == 50_000
