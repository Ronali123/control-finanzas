"""Pantalla Movimientos (maqueta C): cifras que filtran, categorías generales al costado y alta rápida."""
from app.db import db
from app.models import Categoria, Movimiento
from datetime import date


def _gasto(base, categoria, monto, descripcion):
    db.session.add(Movimiento(tipo="gasto", fecha=date(2026, 10, 10), monto=monto, descripcion=descripcion,
                              categoria_id=categoria.id, cuenta_id=base["principal"].id, mes="2026-10"))


def test_las_tres_cifras_son_enlaces_que_filtran_por_tipo(client, base):
    html = client.get("/movimientos/?mes=2026-10").get_data(as_text=True)
    for tipo in ("ingreso", "gasto", "transferencia"):
        assert f"tipo={tipo}" in html
    activo = client.get("/movimientos/?mes=2026-10&tipo=gasto").get_data(as_text=True)
    assert 'aria-current=true' in activo


def test_elegir_una_categoria_general_incluye_sus_subcategorias(client, base):
    general = base["supermercado"]
    sub = Categoria(nombre="Feria", tipo="gasto", padre_id=general.id)
    db.session.add(sub)
    db.session.commit()
    _gasto(base, sub, 7_000, "Verduras de la feria")
    _gasto(base, general, 9_000, "Compra grande")
    db.session.commit()
    html = client_html(client, general.id)
    assert "Verduras de la feria" in html and "Compra grande" in html


def client_html(client, categoria_id):
    return client.get(f"/movimientos/?mes=2026-10&categoria={categoria_id}").get_data(as_text=True)


def test_la_alta_rapida_esta_en_la_pantalla_y_guarda_el_gasto(client, base):
    html = client.get("/movimientos/").get_data(as_text=True)
    assert "Alta rápida" in html and 'action="/movimientos/rapido"' in html
    client.post("/movimientos/rapido", data={"monto": "5.990", "categoria_id": base["supermercado"].id,
                                             "cuenta_id": base["principal"].id, "descripcion": "Pan de la alta rápida"})
    assert Movimiento.query.filter_by(descripcion="Pan de la alta rápida").count() == 1


def test_filtrar_por_categoria_de_gasto_resalta_la_cifra_de_gastos(client, base):
    html = client.get(f"/movimientos/?mes=2026-10&categoria={base['supermercado'].id}").get_data(as_text=True)
    gastos = html.split('class="cifra ')
    assert any(parte.startswith("activa") and "Gastos" in parte[:200] for parte in gastos)
    sin_filtro = client.get("/movimientos/?mes=2026-10").get_data(as_text=True)
    assert 'class="cifra activa' not in sin_filtro


def test_la_lista_no_ofrece_editar_en_pagos_programados_y_la_edicion_directa_avisa(client, base):
    """Un pago de gasto programado no se edita en Movimientos: no hay lápiz y, por URL, avisa sin error."""
    from datetime import date
    from app.models import GastoProgramado, InstanciaGastoProgramado, Movimiento
    from app.db import db
    gp = GastoProgramado(nombre="Internet", monto=20000, dia_vencimiento=5, categoria_id=base["internet"].id, tipo="fijo")
    db.session.add(gp)
    libre = Movimiento(fecha=date(2026, 10, 3), monto=1000, descripcion="Libre", tipo="gasto",
                       cuenta_id=base["principal"].id, categoria_id=base["supermercado"].id, mes="2026-10")
    pagado = Movimiento(fecha=date(2026, 10, 5), monto=20000, descripcion="Internet", tipo="gasto",
                        cuenta_id=base["principal"].id, categoria_id=base["internet"].id, mes="2026-10")
    db.session.add_all([libre, pagado]); db.session.flush()
    db.session.add(InstanciaGastoProgramado(gasto_programado_id=gp.id, mes="2026-10", monto_estimado=20000,
                                            monto_real=20000, estado="pagado", movimiento_id=pagado.id))
    db.session.commit()
    html = client.get("/movimientos/?mes=2026-10").get_data(as_text=True)
    assert f"/movimientos/{libre.id}/editar" in html
    assert f"/movimientos/{pagado.id}/editar" not in html
    r = client.get(f"/movimientos/{pagado.id}/editar")
    assert r.status_code == 302
