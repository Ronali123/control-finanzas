"""Cálculos puros de tarjetas: periodos que varían, cuotas, interés y estimación del facturado."""
from datetime import date

from app.services import tarjetas_calculo as calc
from app.services.tarjetas_calculo import Periodo

SEP = Periodo(date(2026, 8, 21), date(2026, 9, 20), date(2026, 10, 5))
OCT = Periodo(date(2026, 9, 21), date(2026, 10, 20), date(2026, 11, 5))
NOV = Periodo(date(2026, 10, 21), date(2026, 11, 20), date(2026, 12, 5))


def periodos_hasta(fecha_max, reales=(SEP, OCT, NOV), fecha_min=date(2026, 9, 1)):
    return calc.extender_periodos(list(reales), fecha_min, fecha_max)


# --- fechas -----------------------------------------------------------------------------------

def test_sumar_meses_recorta_al_ultimo_dia_del_mes():
    assert calc.sumar_meses(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert calc.sumar_meses(date(2028, 1, 31), 1) == date(2028, 2, 29)  # bisiesto
    assert calc.sumar_meses(date(2026, 12, 15), 1) == date(2027, 1, 15)
    assert calc.sumar_meses(date(2026, 1, 15), -2) == date(2025, 11, 15)


def test_periodo_estimado_a_partir_de_uno_real_queda_contiguo_y_marcado():
    nov = calc.desplazar_periodo(OCT, 1)
    assert (nov.desde, nov.hasta, nov.pagar_hasta) == (NOV.desde, NOV.hasta, NOV.pagar_hasta)
    assert nov.estimado is True and OCT.estimado is False
    anterior = calc.desplazar_periodo(OCT, -1)
    assert (anterior.desde, anterior.hasta) == (SEP.desde, SEP.hasta)


def test_extender_hacia_adelante_marca_estimados_y_no_toca_los_reales():
    lista = periodos_hasta(date(2027, 1, 20))
    assert [p.estimado for p in lista] == [False, False, False, True, True]
    dic, ene = lista[3], lista[4]
    assert (dic.desde, dic.hasta, dic.pagar_hasta) == (date(2026, 11, 21), date(2026, 12, 20), date(2027, 1, 5))
    assert ene.desde == dic.hasta + (date(2026, 12, 21) - date(2026, 12, 20))   # contiguo


def test_extender_hacia_atras_cuando_la_compra_es_anterior_al_primer_periodo():
    lista = calc.extender_periodos([OCT], date(2026, 8, 1), date(2026, 10, 10))
    assert lista[0].desde <= date(2026, 8, 1)
    assert lista[-1].hasta == OCT.hasta
    assert all(p.estimado for p in lista[:-1])


def test_sin_periodos_cargados_se_estima_con_los_dias_de_la_ficha():
    lista = calc.extender_periodos([], date(2026, 10, 17), date(2026, 12, 31), dia_cierre=20, dia_vencimiento=5)
    primero = lista[0]
    assert (primero.desde, primero.hasta, primero.pagar_hasta) == (date(2026, 9, 21), date(2026, 10, 20), date(2026, 11, 5))
    assert all(p.estimado for p in lista)


def test_vencimiento_el_mismo_mes_cuando_es_posterior_al_cierre():
    lista = calc.extender_periodos([], date(2026, 10, 1), date(2026, 10, 2), dia_cierre=5, dia_vencimiento=20)
    assert lista[0].hasta == date(2026, 10, 5) and lista[0].pagar_hasta == date(2026, 10, 20)


def test_sin_periodos_ni_dia_de_cierre_no_hay_de_donde_estimar():
    assert calc.extender_periodos([], date(2026, 10, 17), date(2026, 12, 31)) == []


def test_una_compra_cae_en_el_primer_periodo_cuyo_corte_es_igual_o_posterior():
    lista = periodos_hasta(date(2027, 1, 31))
    assert lista[calc.indice_de_periodo(lista, date(2026, 10, 10))].hasta == OCT.hasta
    assert lista[calc.indice_de_periodo(lista, date(2026, 10, 20))].hasta == OCT.hasta   # el día del corte entra
    assert lista[calc.indice_de_periodo(lista, date(2026, 10, 21))].hasta == NOV.hasta   # el día siguiente, no
    assert calc.indice_de_periodo(lista, date(2030, 1, 1)) is None


# --- compras y cuotas -------------------------------------------------------------------------

def test_compra_al_contado_es_un_solo_cargo_en_su_periodo():
    cargos = calc.asignar_cargos(date(2026, 10, 10), 90_000, 1, 0, False, periodos_hasta(date(2027, 1, 31)))
    assert [(c.n, c.de, c.monto, c.interes, c.periodo.hasta) for c in cargos] == [(1, 1, 90_000, 0, OCT.hasta)]


def test_compra_en_cuotas_reparte_una_cuota_por_periodo():
    cargos = calc.asignar_cargos(date(2026, 10, 10), 120_000, 3, 40_000, False, periodos_hasta(date(2027, 1, 31)))
    assert [c.periodo.hasta for c in cargos] == [date(2026, 10, 20), date(2026, 11, 20), date(2026, 12, 20)]
    assert [c.monto for c in cargos] == [40_000] * 3
    assert cargos[2].periodo.estimado is True and cargos[0].periodo.estimado is False


def test_compra_despues_del_corte_empieza_en_el_periodo_siguiente():
    cargos = calc.asignar_cargos(date(2026, 10, 21), 60_000, 2, 30_000, False, periodos_hasta(date(2027, 1, 31)))
    assert [c.periodo.hasta for c in cargos] == [NOV.hasta, date(2026, 12, 20)]


def test_cuotas_que_cruzan_el_fin_de_anio():
    lista = periodos_hasta(date(2027, 6, 30))
    cargos = calc.asignar_cargos(date(2026, 11, 10), 100_000, 4, 25_000, False, lista)
    assert [c.periodo.hasta.month for c in cargos] == [11, 12, 1, 2]
    assert cargos[2].periodo.hasta.year == 2027


def test_interes_de_la_compra_se_reparte_entre_las_cuotas():
    cargos = calc.asignar_cargos(date(2026, 10, 10), 100_000, 4, 28_000, True, periodos_hasta(date(2027, 3, 31)))
    assert sum(c.interes for c in cargos) == 12_000          # 4 x 28.000 - 100.000
    assert sum(c.capital for c in cargos) == 100_000
    assert all(c.interes == 3_000 for c in cargos)


def test_el_resto_del_interes_va_a_la_ultima_cuota():
    cargos = calc.asignar_cargos(date(2026, 10, 10), 100_000, 3, 35_000, True, periodos_hasta(date(2027, 3, 31)))
    assert [c.interes for c in cargos] == [1_666, 1_666, 1_668]
    assert sum(c.interes for c in cargos) == 5_000


def test_sin_interes_marcado_no_se_separa_interes():
    cargos = calc.asignar_cargos(date(2026, 10, 10), 100_000, 4, 28_000, False, periodos_hasta(date(2027, 3, 31)))
    assert sum(c.interes for c in cargos) == 0


def test_si_los_periodos_no_alcanzan_para_las_cuotas_no_asigna_nada():
    assert calc.asignar_cargos(date(2026, 10, 10), 120_000, 6, 20_000, False, [SEP, OCT, NOV]) == []
    assert calc.asignar_cargos(date(2026, 10, 10), 10_000, 1, 0, False, []) == []


# --- estimación del facturado ----------------------------------------------------------------

def test_saldo_arrastrado_nunca_es_negativo():
    assert calc.saldo_arrastrado(200_000, 120_000) == 80_000
    assert calc.saldo_arrastrado(200_000, 200_000) == 0
    assert calc.saldo_arrastrado(200_000, 250_000) == 0


def test_interes_rotativo_aproximado_usa_la_tasa_mensual():
    assert calc.interes_rotativo_aproximado(100_000, 210) == 2_100     # 2,10 %
    assert calc.interes_rotativo_aproximado(100_000, None) == 0
    assert calc.interes_rotativo_aproximado(0, 210) == 0
    assert calc.interes_rotativo_aproximado(-5_000, 210) == 0


def test_estimar_facturado_suma_cargos_avances_saldo_e_interes():
    e = calc.estimar_facturado(150_000, 20_000, 50_000, 210)
    assert (e.cargos, e.avances, e.saldo_arrastrado, e.interes_rotativo, e.total) == (150_000, 20_000, 50_000, 1_050, 221_050)


def test_estimar_facturado_sin_saldo_previo_no_agrega_interes():
    assert calc.estimar_facturado(90_000, 0, 0, 210).total == 90_000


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


def test_periodo_anterior_estimado_cierra_el_dia_antes_del_siguiente_aunque_el_real_sea_largo():
    largo = Periodo(date(2026, 9, 24), date(2026, 10, 27), date(2026, 11, 11))
    anterior = calc.desplazar_periodo(largo, -1)
    assert (anterior.desde, anterior.hasta, anterior.pagar_hasta) == (date(2026, 8, 24), date(2026, 9, 23), date(2026, 10, 11))


def test_pendiente_hasta_aplica_pagos_y_solo_suma_lo_anterior_al_corte():
    cargos = [(date(2026, 6, 1), 1, 100), (date(2026, 7, 1), 2, 200), (date(2026, 10, 1), 3, 500)]
    assert calc.pendiente_hasta(cargos, [], date(2026, 7, 31)) == 300
    assert calc.pendiente_hasta(cargos, [(date(2026, 8, 1), 9, 150)], date(2026, 7, 31)) == 150  # cubre 100 y 50
    assert calc.pendiente_hasta(cargos, [(date(2026, 5, 1), 9, 150)], date(2026, 7, 31)) == 300   # aún no existían
