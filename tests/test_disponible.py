"""Pruebas del cálculo puro del disponible real y por día (sin base de datos)."""
from datetime import date

from app.services.disponible import (
    EntradaDisponible, calcular_disponible, dias_hasta_proximo_ingreso, dividir_hacia_cero,
)
from app.services.fechas import fecha_en_mes, proximo_ingreso


def entrada(**cambios):
    base = dict(ingresos_recibidos=0, ingresos_esperados=1_800_000, gastado_hasta_hoy=500_000,
                comprometido_pendiente=300_000, ahorro_planificado=150_000,
                hoy=date(2026, 10, 17), proximo_ingreso=date(2026, 10, 30))
    base.update(cambios)
    return EntradaDisponible(**base)


def test_disponible_real_aplica_la_formula():
    r = calcular_disponible(entrada())
    # 1.800.000 - 500.000 - 300.000 - 150.000
    assert r.ingresos_total == 1_800_000
    assert r.disponible_real == 850_000


def test_ingresos_recibidos_y_esperados_se_suman():
    r = calcular_disponible(entrada(ingresos_recibidos=1_000_000, ingresos_esperados=800_000))
    assert r.ingresos_total == 1_800_000
    assert r.disponible_real == 850_000


def test_disponible_por_dia_divide_por_los_dias_hasta_el_proximo_ingreso():
    r = calcular_disponible(entrada())
    assert r.dias_restantes == 13  # del 17 al 29 de octubre, ambos incluidos
    assert r.disponible_por_dia == 850_000 // 13


def test_ultimo_dia_del_mes_con_ingreso_el_dia_1_el_por_dia_es_el_disponible_real():
    r = calcular_disponible(entrada(hoy=date(2026, 10, 31), proximo_ingreso=date(2026, 11, 1)))
    assert r.dias_restantes == 1
    assert r.disponible_por_dia == r.disponible_real


def test_ultimo_dia_del_mes_con_ingreso_el_30_faltan_30_dias():
    hoy = date(2026, 10, 31)
    prox = proximo_ingreso(hoy, [30])
    assert prox == date(2026, 11, 30)
    assert calcular_disponible(entrada(hoy=hoy, proximo_ingreso=prox)).dias_restantes == 30


def test_dia_anterior_al_ingreso_queda_un_solo_dia():
    r = calcular_disponible(entrada(hoy=date(2026, 10, 29), proximo_ingreso=date(2026, 10, 30)))
    assert r.dias_restantes == 1
    assert r.disponible_por_dia == r.disponible_real


def test_mes_sin_ingresos_aun_cuenta_el_ingreso_esperado():
    sin_esperado = calcular_disponible(entrada(ingresos_esperados=0))
    con_esperado = calcular_disponible(entrada(ingresos_esperados=1_800_000))
    assert sin_esperado.ingresos_total == 0
    assert con_esperado.disponible_real - sin_esperado.disponible_real == 1_800_000


def test_mes_sin_ningun_ingreso_da_disponible_negativo_y_por_dia_truncado_hacia_cero():
    r = calcular_disponible(entrada(ingresos_esperados=0, gastado_hasta_hoy=100_000,
                                    comprometido_pendiente=0, ahorro_planificado=0))
    assert r.disponible_real == -100_000
    assert r.disponible_por_dia == -(100_000 // 13)  # -7692, no -7693


def test_gasto_programado_pagado_pasa_de_comprometido_a_gastado_sin_cambiar_el_disponible():
    pendiente = calcular_disponible(entrada(gastado_hasta_hoy=100_000, comprometido_pendiente=24_990))
    pagado = calcular_disponible(entrada(gastado_hasta_hoy=124_990, comprometido_pendiente=0))
    assert pendiente.disponible_real == pagado.disponible_real


def test_ahorro_planificado_se_descuenta():
    sin = calcular_disponible(entrada(ahorro_planificado=0))
    con = calcular_disponible(entrada(ahorro_planificado=150_000))
    assert sin.disponible_real - con.disponible_real == 150_000


def test_dias_restantes_nunca_baja_de_uno():
    assert dias_hasta_proximo_ingreso(date(2026, 10, 30), date(2026, 10, 30)) == 1
    assert dias_hasta_proximo_ingreso(date(2026, 10, 31), date(2026, 10, 30)) == 1


def test_division_hacia_cero():
    assert dividir_hacia_cero(850_000, 13) == 65_384
    assert dividir_hacia_cero(-850_000, 13) == -65_384
    assert dividir_hacia_cero(0, 5) == 0


# --- próximo ingreso y fechas -----------------------------------------------------------------

def test_proximo_ingreso_este_mes_si_aun_no_llega():
    assert proximo_ingreso(date(2026, 10, 17), [30]) == date(2026, 10, 30)


def test_proximo_ingreso_el_mismo_dia_de_ingreso_es_el_del_mes_siguiente():
    assert proximo_ingreso(date(2026, 10, 30), [30]) == date(2026, 11, 30)


def test_proximo_ingreso_en_febrero_usa_el_ultimo_dia_del_mes():
    assert proximo_ingreso(date(2027, 2, 10), [30]) == date(2027, 2, 28)
    assert proximo_ingreso(date(2027, 2, 28), [30]) == date(2027, 3, 30)
    assert proximo_ingreso(date(2028, 2, 10), [30]) == date(2028, 2, 29)  # año bisiesto


def test_proximo_ingreso_cruza_de_año():
    assert proximo_ingreso(date(2026, 12, 31), [30]) == date(2027, 1, 30)


def test_proximo_ingreso_con_varios_ingresos_toma_el_mas_cercano():
    assert proximo_ingreso(date(2026, 10, 17), [30, 25]) == date(2026, 10, 25)


def test_proximo_ingreso_sin_ingresos_configurados_es_el_primero_del_mes_siguiente():
    assert proximo_ingreso(date(2026, 10, 17), []) == date(2026, 11, 1)
    assert proximo_ingreso(date(2026, 12, 17), []) == date(2027, 1, 1)


def test_fecha_en_mes_recorta_al_ultimo_dia():
    assert fecha_en_mes(2026, 4, 31) == date(2026, 4, 30)
    assert fecha_en_mes(2026, 10, 31) == date(2026, 10, 31)
