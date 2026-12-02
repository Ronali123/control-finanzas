"""App instalable (PWA): manifiesto, service worker y página sin conexión son públicos; el resto sigue protegido; el SW no guarda datos."""
import json
import re

import pytest
from werkzeug.security import generate_password_hash

from app import crear_app
from app.db import db


@pytest.fixture
def protegida():
    app = crear_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://", "PASSWORD_HASH": generate_password_hash("una-clave-larga-123"),
                     "LOGIN_REQUERIDO": True})
    app.config["LOGIN_REQUERIDO"] = True
    with app.app_context():
        yield app
        db.session.remove()


def test_el_manifiesto_es_valido_y_publico(protegida):
    r = protegida.test_client().get("/manifest.webmanifest")
    assert r.status_code == 200 and r.headers["Content-Type"].startswith("application/manifest+json")
    m = json.loads(r.get_data(as_text=True))
    assert m["name"] == "Control de Finanzas" and m["short_name"] == "Finanzas"
    assert m["start_url"] == "/" and m["scope"] == "/" and m["display"] == "standalone" and m["lang"] == "es"
    assert re.fullmatch(r"#[0-9a-f]{6}", m["theme_color"]) and re.fullmatch(r"#[0-9a-f]{6}", m["background_color"])
    tamanos = {(i["sizes"], i["purpose"]) for i in m["icons"]}
    assert ("192x192", "any") in tamanos and ("512x512", "any") in tamanos and ("512x512", "maskable") in tamanos


def test_los_colores_del_manifiesto_coinciden_con_tokens_css(client):
    from pathlib import Path
    tokens = (Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "tokens.css").read_text(encoding="utf-8")
    m = client.get("/manifest.webmanifest").get_json(force=True)
    assert re.search(r"--riel:\s*light-dark\(" + m["theme_color"], tokens)
    assert re.search(r"--fondo:\s*light-dark\(" + m["background_color"], tokens)


def test_los_iconos_del_manifiesto_existen(client):
    for icono in client.get("/manifest.webmanifest").get_json(force=True)["icons"]:
        assert client.get(icono["src"]).status_code == 200


def test_sw_publico_con_su_cabecera(protegida):
    r = protegida.test_client().get("/sw.js")
    assert r.status_code == 200 and r.headers["Service-Worker-Allowed"] == "/" and r.headers["Cache-Control"] == "no-cache"
    assert "javascript" in r.headers["Content-Type"]


def test_sin_conexion_es_publica_y_tiene_reintentar(protegida):
    r = protegida.test_client().get("/sin-conexion")
    assert r.status_code == 200 and "Reintentar" in r.get_data(as_text=True)


def test_las_demas_rutas_siguen_exigiendo_ingreso(protegida):
    c = protegida.test_client()
    for ruta in ("/", "/movimientos/", "/reportes", "/respaldos/"):
        r = c.get(ruta)
        assert r.status_code == 302 and "/ingresar" in r.headers["Location"], ruta


def test_el_sw_no_cachea_paginas_ni_datos(client):
    js = client.get("/sw.js").get_data(as_text=True)
    assert "mode === 'navigate'" in js and "caches.match(SIN_CONEXION)" in js
    # solo se guarda en caché con cache.put dentro de la rama de /static/
    assert js.count("cache.put") == 1 and js.index("cache.put") > js.index("/static/")
    assert "peticion.method !== 'GET') return" in js
    # las navegaciones nunca llegan a cache.put: se responden con fetch + página sin conexión
    rama_navegacion = js[js.index("mode === 'navigate'"):js.index("/static/")]
    assert "cache.put" not in rama_navegacion


def test_la_base_enlaza_manifiesto_y_registra_el_sw(client):
    html = client.get("/").get_data(as_text=True)
    assert 'rel="manifest"' in html and 'name="theme-color"' in html and "apple-touch-icon" in html
    assert "mobile-web-app-capable" in html and "serviceWorker.register" in html
