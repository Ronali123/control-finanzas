"""Configuración (maqueta A): menú lateral común a las secciones, Tema y Respaldos."""
import pytest


@pytest.mark.parametrize("ruta", ["/configuracion/cuentas", "/configuracion/categorias", "/configuracion/tema", "/respaldos/"])
def test_todas_las_paginas_de_configuracion_llevan_el_menu_con_tema_y_respaldos(client, base, ruta):
    html = client.get(ruta).get_data(as_text=True)
    assert 'class="cfg-menu' in html and 'href="/configuracion/tema"' in html and 'href="/respaldos/"' in html
    assert 'href="/configuracion/cuentas"' in html and "aria-current=page" in html


def test_la_pagina_de_tema_ofrece_las_tres_opciones(client, base):
    html = client.get("/configuracion/tema").get_data(as_text=True)
    for valor in ("auto", "claro", "oscuro"):
        assert f'name="tema" value="{valor}"' in html
    assert "js/tema_config.js" in html
