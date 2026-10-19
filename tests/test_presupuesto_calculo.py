"""Cálculos puros de estimación y presupuesto."""
import pytest

from app.services.presupuesto_calculo import (
    color_barra, porcentaje, porcentaje_de_dias, promedio_estimado, semaforo_mes,
)


def test_promedio_usa_solo_los_ultimos_n_meses():
    assert promedio_estimado([30_000, 20_000, 10_000, 1_000_000], 3) == 20_000
    assert promedio_estimado([30_000, 20_000, 10_000, 40_000], 6) == 25_000


def test_promedio_con_menos_meses_que_la_ventana_usa_los_que_hay():
    assert promedio_estimado([30_000, 10_000], 3) == 20_000


def test_promedio_sin_historial_es_none():
    assert promedio_estimado([], 3) is None


def test_promedio_redondea_al_peso_mas_cercano():
    assert promedio_estimado([10, 10, 11], 3) == 10    # 10,33
    assert promedio_estimado([10, 11], 3) == 11        # 10,5 sube


@pytest.mark.parametrize("pct,color", [(0, "verde"), (69, "verde"), (70, "amarillo"), (90, "amarillo"), (91, "rojo"), (150, "rojo")])
def test_color_de_la_barra(pct, color):
    assert color_barra(pct) == color


def test_porcentaje_trunca_y_sin_presupuesto_es_cero():
    assert porcentaje(699, 1000) == 69
    assert porcentaje(5, 0) == 0
    assert porcentaje(2000, 1000) == 200


@pytest.mark.parametrize("gastado,dias,color", [(40, 50, "verde"), (50, 50, "verde"), (51, 50, "amarillo"),
                                                (60, 50, "amarillo"), (61, 50, "rojo")])
def test_semaforo_del_mes(gastado, dias, color):
    assert semaforo_mes(gastado, dias) == color


def test_porcentaje_de_dias():
    assert porcentaje_de_dias(17, 31) == 54
    assert porcentaje_de_dias(31, 31) == 100
