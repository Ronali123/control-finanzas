"""Categorías generales y subcategorías (dos niveles)."""
from app import db
from app.models import Categoria


def _crear(client, nombre, **extra):
    return client.post("/configuracion/categorias/guardar", data={"nombre": nombre, "tipo": "gasto", "color": "#64748b", **extra},
                       follow_redirects=True).get_data(as_text=True)


def test_se_crea_una_general_y_se_agrupan_subcategorias(client):
    _crear(client, "Alimentación")
    general = Categoria.query.filter_by(nombre="Alimentación").one()
    _crear(client, "Carnes", padre_id=general.id)
    _crear(client, "Huevos", padre_id=general.id)
    carnes = Categoria.query.filter_by(nombre="Carnes").one()
    assert carnes.padre_id == general.id and {s.nombre for s in general.subcategorias} == {"Carnes", "Huevos"}
    assert carnes.etiqueta.endswith("Alimentación › Carnes")
    html = client.get("/configuracion/categorias").get_data(as_text=True)
    assert "↳" in html and "Categoría principal · 2 subcategorías" in html


def test_una_categoria_existente_pasa_a_ser_subcategoria_sin_perder_sus_datos(client, base):
    _crear(client, "Alimentación")
    general = Categoria.query.filter_by(nombre="Alimentación").one()
    sup = base["supermercado"]
    client.post("/configuracion/categorias/guardar", data={"id": sup.id, "nombre": sup.nombre, "tipo": sup.tipo,
                                                          "color": sup.color, "padre_id": general.id})
    assert db.session.get(Categoria, sup.id).padre_id == general.id


def test_reglas_de_agrupacion(client):
    _crear(client, "Alimentación")
    _crear(client, "Carnes", padre_id=Categoria.query.filter_by(nombre="Alimentación").one().id)
    general, carnes = (Categoria.query.filter_by(nombre=n).one() for n in ("Alimentación", "Carnes"))
    # solo dos niveles: no se puede colgar algo de una subcategoría
    assert "categoría principal válida" in _crear(client, "Lomo", padre_id=carnes.id)
    # una general con subcategorías no puede meterse en otra ni eliminarse
    _crear(client, "Casa")
    casa = Categoria.query.filter_by(nombre="Casa").one()
    r = client.post("/configuracion/categorias/guardar", data={"id": general.id, "nombre": "Alimentación", "tipo": "gasto",
                                                              "color": "#64748b", "padre_id": casa.id}, follow_redirects=True)
    assert "ya tiene subcategorías" in r.get_data(as_text=True)
    assert "tiene subcategorías" in client.post(f"/configuracion/categorias/{general.id}/eliminar", follow_redirects=True).get_data(as_text=True)
    # el tipo debe coincidir
    assert "mismo tipo" in client.post("/configuracion/categorias/guardar", data={"nombre": "Bono", "tipo": "ingreso", "color": "#64748b",
                                                                                   "padre_id": general.id}, follow_redirects=True).get_data(as_text=True)


def test_la_subcategoria_queda_ligada_a_su_categoria_principal_en_el_selector(client):
    _crear(client, "Alimentación")
    general = Categoria.query.filter_by(nombre="Alimentación").one()
    _crear(client, "Carnes", padre_id=general.id)
    carnes = Categoria.query.filter_by(nombre="Carnes").one()
    html = client.get("/movimientos/nuevo").get_data(as_text=True)
    assert f'value="{carnes.id}" data-padre="{general.id}"' in html
    assert "Alimentación" in html


def test_el_formulario_separa_categoria_y_subcategoria_y_ya_no_pide_notas_ni_etiquetas(client):
    _crear(client, "Alimentación")
    _crear(client, "Carnes", padre_id=Categoria.query.filter_by(nombre="Alimentación").one().id)
    html = client.get("/movimientos/nuevo").get_data(as_text=True)
    assert "data-principal" in html and "Subcategoría" in html
    assert 'name="notas"' not in html and 'name="etiquetas"' not in html
    carnes = Categoria.query.filter_by(nombre="Carnes").one()
    r = client.post("/movimientos/nuevo", data={"tipo": "gasto", "fecha": "2026-10-10", "monto": "9.990", "categoria_id": carnes.id,
                                                "cuenta_id": "", "medio": "cuenta"})
    assert r.status_code in (200, 302)


def test_mas_subcategoria_abre_el_formulario_con_la_categoria_elegida(client):
    _crear(client, "Alimentación")
    general = Categoria.query.filter_by(nombre="Alimentación").one()
    html = client.get(f"/configuracion/categorias?padre={general.id}").get_data(as_text=True)
    assert "+ Subcategoría" in html and f'<option value="{general.id}" selected' in html and "Es subcategoría de" in html


def test_los_enlaces_de_editar_abren_en_ventana_y_las_paginas_de_edicion_se_marcan(client, base):
    assert "data-modal" in client.get("/configuracion/categorias").get_data(as_text=True)
    assert "<body data-edicion>" in client.get(f"/configuracion/categorias?editar={base['supermercado'].id}").get_data(as_text=True)
    assert "data-edicion" not in client.get("/configuracion/categorias").get_data(as_text=True).split("<body")[1].split(">")[0]


def test_agregar_es_un_boton_arriba_que_abre_el_formulario_en_ventana(client, base):
    html = client.get("/configuracion/categorias").get_data(as_text=True)
    assert 'aria-label="Agregar"' in html and "nueva=1" in html and 'name="nombre"' not in html.split("<main")[1].split("</main>")[0]
    assert 'name="nombre"' in client.get("/configuracion/categorias?nueva=1").get_data(as_text=True)
    assert 'aria-label="Agregar gasto"' in client.get("/programados/").get_data(as_text=True)
    assert "Agregar gasto programado" in client.get("/programados/nuevo").get_data(as_text=True)


def test_el_icono_de_la_categoria_tiene_selector_de_emojis(client):
    html = client.get("/configuracion/categorias?nueva=1").get_data(as_text=True)
    assert "data-emoji-abrir" in html and 'name="icono"' in html
