"""Validaciones de formularios, formato CLP y conversión de UF."""
import pytest

from app.services import formato, uf, validacion as v
from app.services.validacion import ErrorValidacion


@pytest.mark.parametrize("texto, esperado", [("1.234.567", 1_234_567), ("$25.990", 25_990), ("  500 ", 500), (3000, 3000)])
def test_monto_acepta_formatos_chilenos(texto, esperado):
    assert v.monto(texto, "Monto") == esperado


@pytest.mark.parametrize("texto", ["", "0", "-5", "12,5", "abc", "1e6"])
def test_monto_rechaza_cero_negativos_decimales_y_texto(texto):
    with pytest.raises(ErrorValidacion):
        v.monto(texto, "Monto")


def test_monto_con_minimo_cero_acepta_cero():
    assert v.monto("0", "Saldo", minimo=0) == 0


def test_fecha_invalida():
    with pytest.raises(ErrorValidacion):
        v.fecha("31/02/2026")
    with pytest.raises(ErrorValidacion):
        v.fecha("2026-02-30")


@pytest.mark.parametrize("texto", ["0", "32", "x", ""])
def test_dia_del_mes_invalido(texto):
    with pytest.raises(ErrorValidacion):
        v.dia_del_mes(texto)


def test_campo_requerido():
    with pytest.raises(ErrorValidacion):
        v.requerido("   ", "Nombre")
    assert v.requerido("  Luz ", "Nombre") == "Luz"


def test_formato_clp():
    assert formato.clp(1_234_567) == "$1.234.567"
    assert formato.clp(-45_000) == "-$45.000"
    assert formato.clp(0) == "$0"


def test_uf_texto_a_entero_y_de_vuelta():
    assert uf.texto_a_entero("12,5", 4) == 125_000
    assert uf.texto_a_entero("39.123,45", 2) == 3_912_345
    assert uf.texto_a_entero("12.5", 4) == 125_000
    assert uf.entero_a_texto(125_000, 4) == "12,5"
    assert uf.entero_a_texto(3_912_345, 2) == "39.123,45"


@pytest.mark.parametrize("texto", ["", "abc", "-1", "NaN"])
def test_uf_rechaza_textos_invalidos(texto):
    with pytest.raises(ValueError):
        uf.texto_a_entero(texto, 4)


def test_uf_a_clp_redondea_half_up_con_enteros():
    assert uf.uf_a_clp(125_000, 3_912_345) == 489_043     # 489.043,125
    assert uf.uf_a_clp(10_000, 3_900_050) == 39_001       # 39.000,50 -> sube
    assert uf.uf_a_clp(0, 3_912_345) == 0
