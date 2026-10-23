"""Cálculos puros de tarjetas: periodos por día de cierre, cuotas y aplicación de pagos."""
from datetime import date

from app.services import tarjetas_calculo as calc

# tarjeta que cierra el día 20
SEP = calc.Periodo(date(2026, 8, 21), date(2026, 9, 20))
OCT = calc.Periodo(date(2026, 9, 21), date(2026, 10, 20))
NOV = calc.Periodo(date(2026, 10, 21), date(2026, 11, 20))


def periodos_hasta(fecha_max, fecha_min=date(2026, 9, 1)):
    return calc.periodos_por_cierre(20, fecha_min, fecha_max)


# --- fechas -----------------------------------------------------------------------------------

def test_sumar_meses_recorta_al_ultimo_dia_del_mes():
    assert calc.sumar_meses(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert calc.sumar_meses(date(2028, 1, 31), 1) == date(2028, 2, 29)  # bisiesto
    assert calc.sumar_meses(date(2026, 12, 15), 1) == date(2027, 1, 15)
    assert calc.sumar_meses(date(2026, 1, 15), -2) == date(2025, 11, 15)


def test_los_periodos_salen_del_dia_de_cierre_y_son_contiguos():
    lista = periodos_hasta(date(2027, 1, 20))
    assert OCT in lista and NOV in lista
    assert all(p.hasta.day == 20 for p in lista)
    for anterior, siguiente in zip(lista, lista[1:]):
        assert (siguiente.desde - anterior.hasta).days == 1     # sin huecos ni solapes


def test_el_periodo_cubre_hasta_la_fecha_pedida():
    assert periodos_hasta(date(2027, 1, 31))[-1].hasta >= date(2027, 1, 31)


def test_cierre_en_dia_31_usa_el_ultimo_dia_de_cada_mes():
    lista = calc.periodos_por_cierre(31, date(2026, 1, 15), date(2026, 3, 31))
    assert [p.hasta for p in lista] == [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31)]
    assert lista[1].desde == date(2026, 2, 1)


def test_sin_dia_de_cierre_no_hay_periodos():
    assert calc.periodos_por_cierre(None, date(2026, 10, 17), date(2026, 12, 31)) == []


def test_una_compra_cae_en_el_primer_periodo_cuyo_corte_es_igual_o_posterior():
    lista = periodos_hasta(date(2027, 1, 31))
    assert lista[calc.indice_de_periodo(lista, date(2026, 10, 10))].hasta == OCT.hasta
    assert lista[calc.indice_de_periodo(lista, date(2026, 10, 20))].hasta == OCT.hasta   # el día del corte entra
    assert lista[calc.indice_de_periodo(lista, date(2026, 10, 21))].hasta == NOV.hasta   # el día siguiente, no
    assert calc.indice_de_periodo(lista, date(2030, 1, 1)) is None


# --- compras y cuotas -------------------------------------------------------------------------

def test_compra_al_contado_es_un_solo_cargo_en_su_periodo():
    cargos = calc.asignar_cargos(date(2026, 10, 10), 90_000, 1, 0, periodos_hasta(date(2027, 1, 31)))
    assert [(c.n, c.de, c.monto, c.periodo.hasta) for c in cargos] == [(1, 1, 90_000, OCT.hasta)]


def test_compra_en_cuotas_reparte_una_cuota_por_periodo():
    cargos = calc.asignar_cargos(date(2026, 10, 10), 120_000, 3, 40_000, periodos_hasta(date(2027, 1, 31)))
    assert [c.periodo.hasta for c in cargos] == [date(2026, 10, 20), date(2026, 11, 20), date(2026, 12, 20)]
    assert [c.monto for c in cargos] == [40_000] * 3


def test_compra_despues_del_corte_empieza_en_el_periodo_siguiente():
    cargos = calc.asignar_cargos(date(2026, 10, 21), 60_000, 2, 30_000, periodos_hasta(date(2027, 1, 31)))
    assert [c.periodo.hasta for c in cargos] == [NOV.hasta, date(2026, 12, 20)]


def test_cuotas_que_cruzan_el_fin_de_anio():
    cargos = calc.asignar_cargos(date(2026, 11, 10), 100_000, 4, 25_000, periodos_hasta(date(2027, 6, 30)))
    assert [c.periodo.hasta.month for c in cargos] == [11, 12, 1, 2]
    assert cargos[2].periodo.hasta.year == 2027


def test_si_los_periodos_no_alcanzan_para_las_cuotas_no_asigna_nada():
    assert calc.asignar_cargos(date(2026, 10, 10), 120_000, 6, 20_000, [SEP, OCT, NOV]) == []
    assert calc.asignar_cargos(date(2026, 10, 10), 10_000, 1, 0, []) == []


def test_cupo_utilizado_estimado():
    assert calc.cupo_utilizado_estimado(300_000, 200_000, 50_000, 100_000) == 450_000
    assert calc.cupo_utilizado_estimado(0, 0, 0, 100_000) == 0   # pagar de más no deja cupo negativo


def test_dias_para():
    assert calc.dias_para(date(2026, 10, 20), date(2026, 10, 17)) == 3
    assert calc.dias_para(date(2026, 10, 5), date(2026, 10, 17)) == -12


# --- aplicación de pagos, en el orden en que ocurrieron -------------------------------------------------

def aplicar(cargos, pagos, objetivo="2026-10"):
    return calc.aplicar_pagos(cargos, pagos, objetivo)


def d(mes, dia):
    return date(2026, mes, dia)


def test_una_compra_sin_pagar_queda_por_pagar_y_no_es_gastado():
    a = aplicar([(d(10, 18), 1, 50_000)], [])
    assert (a.cargos, a.por_pagar, a.gastado) == (50_000, 50_000, 0)


def test_al_pagar_el_mismo_dia_pasa_de_por_pagar_a_gastado():
    a = aplicar([(d(10, 18), 1, 50_000)], [(d(10, 18), 2, 50_000)])
    assert (a.por_pagar, a.gastado, a.liberado) == (0, 50_000, 0)
    assert a.por_pagar + a.gastado == 50_000                    # el disponible no cambia al pagar


def test_pago_parcial_del_mes():
    a = aplicar([(d(10, 18), 1, 100_000)], [(d(10, 20), 2, 30_000)])
    assert (a.por_pagar, a.gastado) == (70_000, 30_000)


def test_un_pago_hecho_antes_de_la_compra_no_la_cubre():
    """Caso real: se pagó (deuda vieja) y después se compró. La compra sigue por pagar."""
    a = aplicar([(d(10, 18), 5, 50_000)], [(d(10, 18), 2, 50_000)])
    assert (a.por_pagar, a.exceso, a.gastado) == (50_000, 50_000, 50_000)
    antes = aplicar([(d(10, 10), 1, 50_000)], [(d(10, 18), 2, 50_000)])
    assert antes.por_pagar == 0                                 # pagado después: sí la cubre


def test_el_mismo_dia_manda_el_orden():
    pago_primero = aplicar([(d(10, 18), 7, 40_000)], [(d(10, 18), 3, 40_000)])
    compra_primero = aplicar([(d(10, 18), 3, 40_000)], [(d(10, 18), 7, 40_000)])
    assert pago_primero.por_pagar == 40_000 and compra_primero.por_pagar == 0


def test_pagar_en_octubre_lo_comprado_en_septiembre_no_afecta_octubre():
    a = aplicar([(d(9, 10), 1, 90_000)], [(d(10, 4), 2, 90_000)])
    assert (a.liberado, a.gastado, a.por_pagar, a.cargos) == (90_000, 0, 0, 0)


def test_los_pagos_cubren_primero_lo_mas_antiguo():
    a = aplicar([(d(9, 5), 1, 100_000), (d(10, 5), 2, 60_000)], [(d(10, 20), 3, 130_000)])
    assert a.liberado == 100_000                                  # primero septiembre
    assert (a.pagado_del_mes, a.por_pagar) == (30_000, 30_000)    # lo que sobra, a octubre


def test_un_pago_que_no_cubre_nada_registrado_cuenta_como_gastado():
    a = aplicar([], [(d(10, 18), 1, 20_000)])
    assert (a.exceso, a.gastado) == (20_000, 20_000)


def test_lo_que_sobra_del_pago_es_plata_nueva():
    a = aplicar([(d(10, 18), 1, 50_000)], [(d(10, 18), 2, 150_000)])
    assert (a.pagado_del_mes, a.exceso, a.por_pagar) == (50_000, 100_000, 0)


def test_una_cuota_que_aun_no_se_factura_no_se_cubre_con_un_pago_de_hoy():
    a = aplicar([(d(10, 27), 0, 40_000)], [(d(10, 18), 1, 40_000)])      # la cuota se factura el 27
    assert (a.por_pagar, a.exceso) == (40_000, 40_000)


def test_lo_que_se_pago_antes_no_vuelve_a_aparecer_en_meses_siguientes():
    cargos = [(d(9, 10), 1, 100_000), (d(11, 5), 2, 80_000)]
    pagos = [(d(9, 25), 3, 100_000)]
    assert aplicar(cargos, pagos, "2026-11").por_pagar == 80_000
    assert aplicar(cargos, pagos, "2026-10") == calc.AplicacionPagos(0, 0, 0, 0, 0)


def test_los_hechos_de_meses_posteriores_al_objetivo_no_cuentan():
    a = aplicar([(d(10, 18), 1, 50_000), (d(12, 5), 2, 999_000)], [(d(12, 10), 3, 999_000)])
    assert (a.cargos, a.gastado) == (50_000, 0)
    assert aplicar([], [], "2026-10") == calc.AplicacionPagos(0, 0, 0, 0, 0)



def test_pendiente_hasta_aplica_pagos_y_solo_suma_lo_anterior_al_corte():
    cargos = [(date(2026, 6, 1), 1, 100), (date(2026, 7, 1), 2, 200), (date(2026, 10, 1), 3, 500)]
    assert calc.pendiente_hasta(cargos, [], date(2026, 7, 31)) == 300
    assert calc.pendiente_hasta(cargos, [(date(2026, 8, 1), 9, 150)], date(2026, 7, 31)) == 150  # cubre 100 y 50
    assert calc.pendiente_hasta(cargos, [(date(2026, 5, 1), 9, 150)], date(2026, 7, 31)) == 300   # aún no existían


def test_pendiente_por_periodo_reparte_los_pagos_a_lo_mas_antiguo():
    cierre1, cierre2 = date(2026, 9, 20), date(2026, 10, 20)
    cargos = [(date(2026, 9, 5), 1, 100, cierre1), (date(2026, 10, 5), 2, 200, cierre2)]
    assert calc.pendiente_por_periodo(cargos, []) == {cierre1: 100, cierre2: 200}
    assert calc.pendiente_por_periodo(cargos, [(date(2026, 10, 6), 9, 150)]) == {cierre1: 0, cierre2: 150}
    assert calc.pendiente_por_periodo(cargos, [(date(2026, 9, 1), 9, 150)]) == {cierre1: 100, cierre2: 200}   # aún no existían
