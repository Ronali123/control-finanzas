"""Respaldos de la base de datos."""
import sqlite3
from datetime import datetime

import pytest

from app import crear_app
from app.services import respaldos


@pytest.fixture
def base_real(tmp_path):
    ruta = tmp_path / "finanzas.db"
    con = sqlite3.connect(ruta)
    con.execute("CREATE TABLE t (x INTEGER)")
    con.execute("INSERT INTO t VALUES (42)")
    con.commit()
    con.close()
    return ruta


def test_el_respaldo_es_una_copia_completa(base_real, tmp_path):
    destino = respaldos.crear(base_real, tmp_path / "r", datetime(2026, 10, 27, 9, 30))
    assert destino.name == "finanzas_manual_20261027_093000.db"
    assert sqlite3.connect(destino).execute("SELECT x FROM t").fetchone() == (42,)


def test_un_respaldo_automatico_por_dia_y_se_conservan_14(base_real, tmp_path):
    carpeta = tmp_path / "r"
    assert respaldos.respaldo_diario(base_real, carpeta, datetime(2026, 10, 1, 8)) is not None
    assert respaldos.respaldo_diario(base_real, carpeta, datetime(2026, 10, 1, 20)) is None     # ya hay uno hoy
    for dia in range(2, 21):
        respaldos.respaldo_diario(base_real, carpeta, datetime(2026, 10, dia, 8))
    respaldos.crear(base_real, carpeta, datetime(2026, 10, 5, 12))                              # manual: no se borra
    autos = [r for r in respaldos.listar(carpeta) if r.automatico]
    assert len(autos) == respaldos.AUTOMATICOS_A_CONSERVAR and autos[0].nombre.startswith("finanzas_auto_20261020")
    assert any(not r.automatico for r in respaldos.listar(carpeta))


def test_no_se_puede_pedir_un_archivo_fuera_de_la_carpeta(base_real, tmp_path):
    carpeta = tmp_path / "r"
    respaldos.crear(base_real, carpeta, datetime(2026, 10, 27))
    assert respaldos.ruta_de(carpeta, "../finanzas.db") is None
    assert respaldos.ruta_de(carpeta, "otro.txt") is None
    assert respaldos.ruta_de(carpeta, "finanzas_manual_20261027_000000.db") is not None


def test_pantalla_crear_y_descargar(base_real, tmp_path):
    app = crear_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://", "DB_ARCHIVO": str(base_real),
                     "RESPALDOS_DIR": str(tmp_path / "r")})
    c = app.test_client()
    assert "Aún no hay respaldos" in c.get("/respaldos/").get_data(as_text=True)
    assert c.post("/respaldos/crear").status_code == 302
    assert "Manual" in c.get("/respaldos/").get_data(as_text=True)
    nombre = respaldos.listar(tmp_path / "r")[0].nombre
    r = c.get(f"/respaldos/descargar/{nombre}")
    assert r.status_code == 200 and r.data[:6] == b"SQLite"
    assert c.get("/respaldos/descargar/inexistente.db").status_code == 302
