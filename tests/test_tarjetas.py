"""Tarjetas con base de datos: compras, disponible sin doble conteo, pagos, avances y resumen por día de cierre."""
from datetime import date

import pytest

from app.db import db
from app.models import CompraTarjeta, Movimiento, TarjetaCredito
from app.services import consultas, tarjetas
from app.services.programados import ErrorNegocio
from app.services.saldos import saldos_de_cuentas
from tests.conftest import HOY   # 2026-10-17


@pytest.fixture
def tarjeta(base):
    """Tarjeta que cierra el día 20: hoy (17/10) está en el periodo 21/09 – 20/10."""
    t = TarjetaCredito(nombre="Mastercard", banco="Itaú", cupo_total=1_500_000, dia_cierre=20)
    db.session.add(t)
    db.session.commit()
    return t


def comprar(tarjeta, base, monto, fecha=date(2026, 10, 10), cuotas=1, valor_cuota=0, desc="Compra"):
    return tarjetas.registrar_compra(tarjeta, fecha, desc, base["supermercado"], monto, cuotas, valor_cuota)


def disponible():
    return consultas.resumen_mes(HOY)["resultado"].disponible_real


def resumen(tarjeta, hoy=HOY):
    return tarjetas.resumen_tarjeta(tarjeta, hoy)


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


def test_sin_valor_de_cuota_las_cuotas_son_iguales_y_sin_interes(tarjeta, base):
    c = comprar(tarjeta, base, 120_000, cuotas=3).compra
    assert (c.valor_cuota, c.con_interes) == (40_000, False)


def test_compra_despues_del_corte_se_factura_en_el_periodo_siguiente(tarjeta, base):
    r = comprar(tarjeta, base, 50_000, fecha=date(2026, 10, 21))
    assert r.primer_cargo.periodo.hasta == date(2026, 11, 20)


def test_validaciones_de_compra(tarjeta, base):
    with pytest.raises(ErrorNegocio):
        comprar(tarjeta, base, 0)
    with pytest.raises(ErrorNegocio):
        comprar(tarjeta, base, 100_000, cuotas=0)
    with pytest.raises(ErrorNegocio):
        comprar(tarjeta, base, 100_000, cuotas=61, valor_cuota=2_000)
    assert CompraTarjeta.query.count() == 0


def test_eliminar_la_compra_borra_sus_movimientos(tarjeta, base):
    antes = disponible()
    compra = comprar(tarjeta, base, 100_000, cuotas=4, valor_cuota=25_000).compra
    tarjetas.eliminar_compra(compra)
    assert Movimiento.query.count() == 0 and CompraTarjeta.query.count() == 0
    assert disponible() == antes


def test_tarjeta_sin_dia_de_cierre_avisa_que_falta(base):
    t = TarjetaCredito(nombre="Sin cierre", cupo_total=500_000)
    db.session.add(t)
    db.session.commit()
    r = comprar(t, base, 30_000)
    assert r.primer_cargo is None
    assert resumen(t).sin_cierre is True and resumen(t).cierre is None


# --- pagos ------------------------------------------------------------------------------------

def test_el_pago_de_la_tarjeta_baja_la_cuenta_pero_no_es_gasto(tarjeta, base):
    comprar(tarjeta, base, 90_000, fecha=date(2026, 9, 25))
    antes = disponible()
    saldo_antes = saldos_de_cuentas()[base["principal"].id]
    tarjetas.registrar_pago(tarjeta, base["principal"], 90_000, date(2026, 10, 4))
    assert disponible() == antes                                         # no es gasto: ya se contó al comprar
    assert saldos_de_cuentas()[base["principal"].id] == saldo_antes - 90_000
    assert consultas.resumen_mes(HOY)["entrada"].gastado_hasta_hoy == 0  # septiembre no entra en octubre


def test_monto_de_pago_invalido(tarjeta, base):
    with pytest.raises(ErrorNegocio):
        tarjetas.registrar_pago(tarjeta, base["principal"], 0, HOY)


# --- avances ----------------------------------------------------------------------------------

def test_cupo_estimado(tarjeta, base):
    tarjeta.cupo_utilizado_inicial = 300_000
    db.session.commit()
    comprar(tarjeta, base, 200_000)
    tarjetas.registrar_pago(tarjeta, base["principal"], 100_000, HOY)
    cupo = tarjetas.resumen_cupo(tarjeta)
    assert cupo["utilizado_estimado"] == 400_000 and cupo["disponible_estimado"] == 1_100_000


def test_aviso_si_la_compra_supera_el_cupo_disponible(tarjeta, base):
    tarjeta.cupo_total = 1_000_000
    tarjeta.cupo_utilizado_inicial = 300_000
    db.session.commit()
    assert comprar(tarjeta, base, 600_000).excede_cupo is False
    assert comprar(tarjeta, base, 800_000).excede_cupo is True


# --- resumen: cuánto pagar antes del cierre ----------------------------------------------------

def test_el_aviso_solo_aparece_cerca_del_cierre(tarjeta, base):
    comprar(tarjeta, base, 90_000, fecha=date(2026, 10, 10))
    assert resumen(tarjeta, date(2026, 10, 10)).hay_aviso is False           # faltan 10 días
    assert resumen(tarjeta, date(2026, 10, 18)).hay_aviso is True


def test_sin_nada_por_pagar_no_hay_aviso(tarjeta, base):
    assert resumen(tarjeta).hay_aviso is False


def test_el_pago_antes_del_cierre_aparece_en_proximos_vencimientos(tarjeta, base):
    comprar(tarjeta, base, 90_000)
    items = [i for i in consultas.proximos_vencimientos(HOY, resumenes_tarjetas=[resumen(tarjeta)]) if "tarjeta" in i["nombre"].lower()]
    assert len(items) == 1
    assert items[0]["monto"] == 90_000 and items[0]["fecha"] == date(2026, 10, 19)   # el día antes del cierre


# --- «Gastado» es dinero que salió; lo comprado con tarjeta queda «por pagar» -------------------------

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
    tarjetas.registrar_pago(tarjeta, base["principal"], 50_000, HOY)
    assert (entrada().gastado_hasta_hoy, entrada().comprometido_pendiente) == (50_000, 0)
    assert disponible() == despues_de_comprar
    assert saldos_de_cuentas()[base["principal"].id] == 500_000 - 50_000       # ahora sí salió de la cuenta


def test_pago_parcial_mueve_solo_lo_pagado(tarjeta, base):
    comprar(tarjeta, base, 50_000, fecha=HOY)
    despues_de_comprar = disponible()
    tarjetas.registrar_pago(tarjeta, base["principal"], 30_000, HOY)
    assert (entrada().gastado_hasta_hoy, entrada().comprometido_pendiente) == (30_000, 20_000)
    assert disponible() == despues_de_comprar


def test_pagar_en_el_mes_siguiente_lo_comprado_antes_no_vuelve_a_bajar_el_disponible(tarjeta, base):
    """Se compró en septiembre (ya descontado entonces) y se paga en octubre: octubre no se entera."""
    comprar(tarjeta, base, 90_000, fecha=date(2026, 9, 25))
    antes = disponible()
    tarjetas.registrar_pago(tarjeta, base["principal"], 90_000, date(2026, 10, 4))
    assert disponible() == antes and entrada().gastado_hasta_hoy == 0
    assert consultas.resumen_mes(HOY)["tarjetas"].liberado == 90_000


def test_pagar_la_deuda_que_ya_tenias_antes_de_usar_la_app_si_baja_el_disponible(tarjeta, base):
    tarjeta.cupo_utilizado_inicial = 180_000
    db.session.commit()
    antes = disponible()
    tarjetas.registrar_pago(tarjeta, base["principal"], 100_000, HOY)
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
    tarjetas.registrar_pago(tarjeta, base["principal"], 50_000, HOY)
    assert disponible() == despues_de_comprar                  # el pago solo mueve «por pagar» a «gastado»
    assert (entrada().gastado_hasta_hoy, entrada().comprometido_pendiente) == (50_000, 0)


def test_con_deuda_inicial_lo_que_sobra_del_pago_si_baja_el_disponible(tarjeta, base):
    tarjeta.cupo_utilizado_inicial = 759_209
    db.session.commit()
    comprar(tarjeta, base, 50_000, fecha=HOY)
    despues_de_comprar = disponible()
    tarjetas.registrar_pago(tarjeta, base["principal"], 150_000, HOY)   # 50.000 de la compra + 100.000 de deuda vieja
    assert disponible() == despues_de_comprar - 100_000


def test_un_pago_hecho_antes_de_la_compra_no_la_cubre(tarjeta, base):
    """Caso real: hoy se pagó deuda vieja (sin compras registradas) y después se compra. La compra queda por pagar."""
    tarjetas.registrar_pago(tarjeta, base["principal"], 50_000, HOY)
    antes = disponible()
    comprar(tarjeta, base, 50_000, fecha=HOY)
    assert disponible() == antes - 50_000
    assert consultas.resumen_mes(HOY)["tarjetas"].por_pagar == 50_000


# --- detalle de lo comprado al contado en el ciclo -------------------------------------------------------

def test_resumen_lista_solo_lo_contado_desde_el_ultimo_cierre(tarjeta, base):
    comprar(tarjeta, base, 40_000, fecha=date(2026, 9, 20), desc="Antes del ciclo")      # el ciclo parte el 21/09
    comprar(tarjeta, base, 90_000, fecha=date(2026, 9, 25), desc="Super")
    comprar(tarjeta, base, 30_000, fecha=date(2026, 10, 10), desc="Farmacia")
    comprar(tarjeta, base, 120_000, fecha=date(2026, 10, 12), cuotas=3, desc="TV")        # en cuotas: no entra
    r = resumen(tarjeta)
    assert (r.cierre, r.dias_para_cierre, r.desde) == (date(2026, 10, 20), 3, date(2026, 9, 21))
    assert [f.compra.descripcion for f in r.contado] == ["Super", "Farmacia"]
    assert (r.total_contado, r.pagado, r.por_pagar) == (120_000, 0, 120_000)
    assert r.hay_aviso is True                                                          # faltan 3 días


def test_los_pagos_del_ciclo_cubren_primero_lo_mas_antiguo(tarjeta, base):
    comprar(tarjeta, base, 90_000, fecha=date(2026, 9, 25), desc="Super")
    comprar(tarjeta, base, 30_000, fecha=date(2026, 10, 10), desc="Farmacia")
    tarjetas.registrar_pago(tarjeta, base["principal"], 100_000, HOY)
    r = resumen(tarjeta)
    assert [(f.pagado, f.pendiente) for f in r.contado] == [(90_000, 0), (10_000, 20_000)]
    assert (r.pagado, r.por_pagar) == (100_000, 20_000)


def test_pagar_todo_lo_contado_apaga_el_aviso(tarjeta, base):
    comprar(tarjeta, base, 90_000, fecha=date(2026, 10, 10))
    tarjetas.registrar_pago(tarjeta, base["principal"], 90_000, HOY)
    r = resumen(tarjeta)
    assert (r.por_pagar, r.hay_aviso) == (0, False)


def test_un_pago_de_un_ciclo_anterior_no_cuenta_en_este(tarjeta, base):
    comprar(tarjeta, base, 90_000, fecha=date(2026, 10, 10))
    tarjetas.registrar_pago(tarjeta, base["principal"], 50_000, date(2026, 9, 5))
    assert resumen(tarjeta).por_pagar == 90_000


def test_pagar_mas_de_lo_contado_no_deja_por_pagar_negativo(tarjeta, base):
    comprar(tarjeta, base, 10_000, fecha=date(2026, 10, 10))
    tarjetas.registrar_pago(tarjeta, base["principal"], 50_000, HOY)
    assert resumen(tarjeta).por_pagar == 0


def test_fijar_cupo_deja_el_utilizado_que_escribes_y_luego_se_mueve_solo(tarjeta, base):
    comprar(tarjeta, base, 100_000)
    tarjetas.fijar_cupo(tarjeta, 2_000_000, 800_000)
    cupo = tarjetas.resumen_cupo(tarjeta)
    assert (cupo["total"], cupo["utilizado_estimado"], cupo["disponible_estimado"]) == (2_000_000, 800_000, 1_200_000)
    comprar(tarjeta, base, 50_000)
    assert tarjetas.resumen_cupo(tarjeta)["utilizado_estimado"] == 850_000
    tarjetas.registrar_pago(tarjeta, base["principal"], 150_000, HOY)
    assert tarjetas.resumen_cupo(tarjeta)["utilizado_estimado"] == 700_000
    with pytest.raises(ErrorNegocio):
        tarjetas.fijar_cupo(tarjeta, -1, 0)


# --- las cuotas son solo informativas -------------------------------------------------------------------

def test_una_compra_en_cuotas_no_toca_disponible_cupo_ni_por_pagar(tarjeta, base):
    antes = disponible()
    cupo_antes = tarjetas.resumen_cupo(tarjeta)
    comprar(tarjeta, base, 300_000, cuotas=3, valor_cuota=100_000, fecha=date(2026, 10, 10))
    mov = Movimiento.query.one()
    assert mov.monto == 100_000 and "cuota 1/3" in mov.descripcion         # queda el movimiento, como información
    assert disponible() == antes                                            # no es dinero que salió ni comprometido
    assert tarjetas.resumen_cupo(tarjeta) == cupo_antes
    r = resumen(tarjeta)
    assert (r.total_contado, r.por_pagar, r.hay_aviso) == (0, 0, False)
    assert tarjetas.tarjetas_del_mes("2026-10", HOY).por_pagar == 0
    assert tarjetas.tarjetas_del_mes("2026-11", date(2026, 11, 25)).por_pagar == 0


def test_la_seccion_de_cuotas_dice_en_que_meses_se_factura_cada_cuota(tarjeta, base):
    comprar(tarjeta, base, 300_000, cuotas=3, valor_cuota=100_000, fecha=date(2026, 10, 10), desc="TV")   # cierra el 20/10
    r = resumen(tarjeta)
    assert [f.compra.descripcion for f in r.cuotas] == ["TV"]
    assert (r.cuotas[0].primer_mes, r.cuotas[0].ultimo_mes, r.cuotas[0].facturadas) == ("2026-10", "2026-12", 0)
    assert [(m["mes"], m["total"]) for m in r.cuotas_por_mes] == [("2026-10", 100_000), ("2026-11", 100_000), ("2026-12", 100_000)]


def test_si_compras_despues_del_cierre_la_primera_cuota_cae_en_el_cierre_siguiente(tarjeta, base):
    comprar(tarjeta, base, 200_000, cuotas=2, valor_cuota=100_000, fecha=date(2026, 10, 21), desc="Notebook")  # después del cierre del 20
    f = resumen(tarjeta, date(2026, 10, 23)).cuotas[0]
    assert (f.primer_mes, f.ultimo_mes) == ("2026-11", "2026-12")


def test_las_cuotas_ya_facturadas_se_cuentan_y_una_compra_terminada_desaparece(tarjeta, base):
    comprar(tarjeta, base, 300_000, cuotas=3, valor_cuota=100_000, fecha=date(2026, 8, 10), desc="TV")     # cierres: 20/8, 20/9, 20/10
    f = resumen(tarjeta, date(2026, 10, 5)).cuotas[0]
    assert f.facturadas == 2
    assert resumen(tarjeta, date(2026, 10, 25)).cuotas == []                                                  # ya se facturaron las 3


def test_las_cuotas_no_entran_al_cupo_aunque_se_paguen(tarjeta, base):
    tarjeta.cupo_utilizado_inicial = 500_000
    db.session.commit()
    comprar(tarjeta, base, 300_000, cuotas=3, valor_cuota=100_000)
    assert tarjetas.resumen_cupo(tarjeta)["utilizado_estimado"] == 500_000


def test_pagar_el_estado_a_inicio_de_mes_baja_el_disponible_de_ese_mes(tarjeta, base):
    """Pagas al inicio del mes el estado: contado de octubre (no pagado antes del cierre) + cuotas: todo baja el disponible de noviembre."""
    comprar(tarjeta, base, 100_000, fecha=date(2026, 10, 10))
    comprar(tarjeta, base, 300_000, cuotas=3, valor_cuota=165_000 // 1, fecha=date(2026, 10, 12))
    hoy_nov = date(2026, 11, 3)
    tarjetas.registrar_pago(tarjeta, base["principal"], 265_000, hoy_nov)
    nov = tarjetas.tarjetas_del_mes("2026-11", hoy_nov)
    assert (nov.liberado, nov.pagado) == (0, 265_000)   # lo contado no pagado antes del cierre ya era estado de cuenta: todo es plata nueva de noviembre



# --- lo contado que no pagas antes del cierre pasa al estado de cuenta --------------------------------------

def test_lo_contado_sin_pagar_deja_de_afectar_el_disponible_al_cerrar_el_ciclo(tarjeta, base):
    comprar(tarjeta, base, 100_000, fecha=date(2026, 10, 10))                    # el ciclo cierra el 20/10
    antes_del_cierre = date(2026, 10, 20)
    assert tarjetas.tarjetas_del_mes("2026-10", antes_del_cierre).por_pagar == 100_000   # el día del cierre aún cuenta
    despues = date(2026, 10, 21)
    assert tarjetas.tarjetas_del_mes("2026-10", despues).por_pagar == 0                  # ya pasó al estado de cuenta
    assert tarjetas.resumen_tarjeta(tarjeta, despues).por_pagar == 0                     # nuevo ciclo, nada por pagar


def test_al_cerrar_el_ciclo_sube_el_disponible_y_al_pagar_el_estado_baja_el_del_mes_del_pago(tarjeta, base):
    comprar(tarjeta, base, 100_000, fecha=date(2026, 10, 10))
    comprometido = lambda hoy: consultas.resumen_mes(hoy)["entrada"].comprometido_pendiente
    assert comprometido(date(2026, 10, 19)) == 100_000
    assert comprometido(date(2026, 10, 21)) == 0
    tarjetas.registrar_pago(tarjeta, base["principal"], 100_000, date(2026, 11, 3))
    nov = consultas.resumen_mes(date(2026, 11, 3))["entrada"]
    assert nov.gastado_hasta_hoy == 100_000                                              # sale plata nueva en noviembre


def test_lo_pagado_antes_del_cierre_sigue_siendo_gastado_despues_del_cierre(tarjeta, base):
    comprar(tarjeta, base, 100_000, fecha=date(2026, 10, 10))
    tarjetas.registrar_pago(tarjeta, base["principal"], 100_000, date(2026, 10, 15))
    e = consultas.resumen_mes(date(2026, 10, 25))["entrada"]
    assert (e.gastado_hasta_hoy, e.comprometido_pendiente) == (100_000, 0)


def test_un_pago_parcial_antes_del_cierre_no_deja_el_resto_afectando_despues(tarjeta, base):
    comprar(tarjeta, base, 100_000, fecha=date(2026, 10, 10))
    tarjetas.registrar_pago(tarjeta, base["principal"], 60_000, date(2026, 10, 15))
    e = consultas.resumen_mes(date(2026, 10, 25))["entrada"]
    assert (e.gastado_hasta_hoy, e.comprometido_pendiente) == (60_000, 0)                # los 40.000 restantes pasaron al estado


# --- lo contado del ciclo anterior que sigue sin pagar -------------------------------------------------

def test_lo_contado_antes_del_cierre_y_sin_pagar_queda_como_estado_anterior(tarjeta, base):
    comprar(tarjeta, base, 100_000, fecha=date(2026, 10, 10))                  # cierra el 20/10
    r = resumen(tarjeta, date(2026, 10, 23))
    assert (r.estado_anterior, r.por_pagar, r.pagado) == (100_000, 0, 0)
    assert r.cierre_anterior == date(2026, 10, 20)


def test_los_pagos_cubren_primero_el_estado_anterior_y_lo_que_sobra_lo_de_ahora(tarjeta, base):
    comprar(tarjeta, base, 100_000, fecha=date(2026, 10, 10))
    comprar(tarjeta, base, 70_000, fecha=date(2026, 10, 22))
    tarjetas.registrar_pago(tarjeta, base["principal"], 40_000, date(2026, 10, 23))
    r = resumen(tarjeta, date(2026, 10, 23))
    assert (r.estado_anterior, r.pagado, r.por_pagar) == (60_000, 0, 70_000)
    tarjetas.registrar_pago(tarjeta, base["principal"], 90_000, date(2026, 10, 24))
    r = resumen(tarjeta, date(2026, 10, 24))
    assert (r.estado_anterior, r.pagado, r.por_pagar) == (0, 30_000, 40_000)


def test_un_pago_antes_del_cierre_deja_el_estado_anterior_en_cero(tarjeta, base):
    comprar(tarjeta, base, 100_000, fecha=date(2026, 10, 10))
    tarjetas.registrar_pago(tarjeta, base["principal"], 100_000, date(2026, 10, 18))
    assert resumen(tarjeta, date(2026, 10, 23)).estado_anterior == 0


def test_la_pestana_avisa_del_estado_anterior(client, tarjeta, base):
    comprar(tarjeta, base, 100_000, fecha=date(2026, 9, 10))
    html = client.get("/tarjetas/").get_data(as_text=True)                     # hoy 17/10: el ciclo anterior cerró el 20/9 y la compra es de antes
    assert "estado de cuenta anterior" in html and "$100.000" in html


# --- tipo de pago: facturación vs. pago anticipado -------------------------------------------------------

def test_el_pago_de_facturacion_no_cubre_compras_registradas_y_baja_el_disponible(tarjeta, base):
    comprar(tarjeta, base, 100_000, fecha=date(2026, 10, 10))
    antes = tarjetas.tarjetas_del_mes("2026-10", HOY)
    tarjetas.registrar_pago(tarjeta, base["principal"], 80_000, HOY, tipo_pago="facturacion")
    despues = tarjetas.tarjetas_del_mes("2026-10", HOY)
    assert despues.por_pagar == antes.por_pagar == 100_000          # la compra sigue por pagar
    assert despues.pagado - antes.pagado == 80_000                   # y la plata que salió pesa en el mes


def test_el_pago_anticipado_sigue_cubriendo_compras(tarjeta, base):
    comprar(tarjeta, base, 100_000, fecha=date(2026, 10, 10))
    tarjetas.registrar_pago(tarjeta, base["principal"], 100_000, HOY, tipo_pago="anticipado")
    r = resumen(tarjeta, HOY)
    assert (r.pagado, r.por_pagar) == (100_000, 0)


def test_tipo_de_pago_invalido_se_rechaza(tarjeta, base):
    with pytest.raises(tarjetas.ErrorNegocio):
        tarjetas.registrar_pago(tarjeta, base["principal"], 1_000, HOY, tipo_pago="otro")


def test_el_pago_de_facturacion_limpia_los_caducados(tarjeta, base):
    comprar(tarjeta, base, 100_000, fecha=date(2026, 10, 10))                  # cierra el 20/10
    r = resumen(tarjeta, date(2026, 10, 23))
    assert [f.pendiente for f in r.caducados] == [100_000] and r.estado_anterior == 100_000
    tarjetas.registrar_pago(tarjeta, base["principal"], 100_000, date(2026, 10, 24), tipo_pago="facturacion")
    r = resumen(tarjeta, date(2026, 10, 24))
    assert r.caducados == [] and r.estado_anterior == 0
    assert Movimiento.query.filter_by(tipo="gasto").count() == 1               # el gasto sigue registrado en su categoría


def test_ruta_pagar_con_tipo_de_pago(client, tarjeta, base):
    r = client.post(f"/tarjetas/{tarjeta.id}/pagar", data={"monto": "50.000", "cuenta_id": base["principal"].id,
                                                           "fecha": "2026-10-17", "tipo_pago": "facturacion"}, follow_redirects=True)
    assert "limpia la lista de caducados" in r.get_data(as_text=True)
    assert Movimiento.query.filter_by(tipo="pago_tarjeta").one().tipo_pago == "facturacion"
    html = client.get(f"/tarjetas/?t={tarjeta.id}").get_data(as_text=True)
    assert "¿Qué estás pagando?" in html and "Facturación" in html
