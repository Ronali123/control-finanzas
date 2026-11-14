"""Acceso con contraseña única: protege todas las páginas, bloquea tras varios fallos y no redirige a sitios externos."""
from datetime import timedelta

import pytest
from werkzeug.security import generate_password_hash

from app import crear_app
from app.db import db
from app.reloj import ahora
from app.services import acceso

CLAVE = "una-clave-larga-123"


@pytest.fixture
def protegida():
    app = crear_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://", "PASSWORD_HASH": generate_password_hash(CLAVE),
                     "LOGIN_REQUERIDO": True})
    app.config["LOGIN_REQUERIDO"] = True
    with app.app_context():
        yield app
        db.session.remove()


def ingresar(client, clave=CLAVE, **extra):
    return client.post("/ingresar", data={"clave": clave, **extra})


def test_sin_contrasena_configurada_local_queda_abierto(client):
    assert client.get("/").status_code == 200
    assert client.get("/ingresar").status_code == 302


def test_toda_pagina_pide_la_contrasena(protegida):
    c = protegida.test_client()
    for ruta in ("/", "/movimientos/", "/tarjetas/", "/configuracion/cuentas", "/respaldos/"):
        r = c.get(ruta)
        assert r.status_code == 302 and "/ingresar" in r.headers["Location"], ruta
    assert c.post("/movimientos/1/eliminar").status_code == 302   # tampoco se puede escribir sin ingresar


def test_la_pagina_de_ingreso_y_los_estaticos_son_publicos(protegida):
    c = protegida.test_client()
    assert c.get("/ingresar").status_code == 200
    assert c.get("/static/css/styles.css").status_code == 200


def test_contrasena_correcta_abre_y_vuelve_a_la_pagina_pedida(protegida):
    c = protegida.test_client()
    r = c.get("/movimientos/?mes=2026-10")
    r = ingresar(c, siguiente=r.headers["Location"].split("siguiente=")[1].replace("%2F", "/").replace("%3F", "?").replace("%3D", "="))
    assert r.status_code == 302 and r.headers["Location"].startswith("/movimientos/")
    assert c.get("/").status_code == 200


def test_contrasena_incorrecta_no_abre(protegida):
    c = protegida.test_client()
    r = ingresar(c, "otra-clave-larga")
    assert r.status_code == 401 and "incorrecta" in r.get_data(as_text=True)
    assert c.get("/").status_code == 302


def test_cinco_fallos_bloquean_incluso_la_clave_correcta(protegida):
    c = protegida.test_client()
    for _ in range(acceso.MAX_FALLOS):
        ingresar(c, "mala-mala-mala")
    r = ingresar(c)                                   # la correcta, pero estamos bloqueados
    assert r.status_code == 429 and "Espera" in r.get_data(as_text=True)
    assert c.get("/").status_code == 302


def test_pasado_el_bloqueo_se_puede_volver_a_intentar(protegida):
    c = protegida.test_client()
    for _ in range(acceso.MAX_FALLOS):
        ingresar(c, "mala-mala-mala")
    assert acceso.minutos_de_bloqueo(ahora()) > 0
    assert acceso.minutos_de_bloqueo(ahora() + timedelta(minutes=acceso.BLOQUEO_MINUTOS + 1)) == 0
    assert acceso.intentar(protegida.config["PASSWORD_HASH"], CLAVE, ahora() + timedelta(minutes=acceso.BLOQUEO_MINUTOS + 1)) == "ok"


def test_un_ingreso_correcto_reinicia_los_fallos(protegida):
    c = protegida.test_client()
    for _ in range(acceso.MAX_FALLOS - 1):
        ingresar(c, "mala-mala-mala")
    assert ingresar(c).status_code == 302
    for _ in range(acceso.MAX_FALLOS - 1):
        ingresar(c, "mala-mala-mala")
    assert ingresar(c).status_code == 302            # no quedó bloqueado


def test_salir_cierra_la_sesion(protegida):
    c = protegida.test_client()
    ingresar(c)
    assert c.get("/").status_code == 200
    c.post("/salir")
    assert c.get("/").status_code == 302


def test_cambiar_la_contrasena_cierra_las_sesiones_abiertas(protegida):
    c = protegida.test_client()
    ingresar(c)
    protegida.config["PASSWORD_HASH"] = generate_password_hash("clave-nueva-larga")
    assert c.get("/").status_code == 302


@pytest.mark.parametrize("destino", ["https://malo.com", "//malo.com", "/\\malo.com", "javascript:alert(1)"])
def test_no_redirige_a_otros_sitios(protegida, destino):
    c = protegida.test_client()
    r = ingresar(c, siguiente=destino)
    assert r.status_code == 302 and r.headers["Location"] == "/"


def test_en_la_nube_sin_contrasena_configurada_queda_cerrado(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'nube.db').as_posix()}")      # cualquier URL cuenta como «nube»
    monkeypatch.setenv("SECRET_KEY", "x" * 40)
    monkeypatch.delenv("APP_PASSWORD_HASH", raising=False)
    app = crear_app({"TESTING": True, "SQLALCHEMY_ENGINE_OPTIONS": {}})
    with app.app_context():
        c = app.test_client()
        assert c.get("/").status_code == 302
        r = c.get("/ingresar")
        assert r.status_code == 503 and "APP_PASSWORD_HASH" in r.get_data(as_text=True)


def test_en_la_nube_exige_una_clave_secreta_propia(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        crear_app()


def test_el_menu_muestra_salir_solo_con_contrasena(protegida, client):
    c = protegida.test_client()
    ingresar(c)
    assert "Cerrar sesión" in c.get("/").get_data(as_text=True)
    assert "Cerrar sesión" not in client.get("/").get_data(as_text=True)
