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


# --- editar un gasto de cuenta y pasarlo a tarjeta -------------------------------------------

def _gasto_de_cuenta(base, monto=30000, desc="Cena"):
    from datetime import date
    from app.db import db
    from app.models import Movimiento
    m = Movimiento(fecha=date(2026, 10, 3), monto=monto, descripcion=desc, tipo="gasto", cuenta_id=base["principal"].id,
                   categoria_id=base["supermercado"].id, mes="2026-09")
    db.session.add(m)
    db.session.commit()
    return m


def _datos_edicion(base, m, tarjeta, **extra):
    d = {"tipo": "gasto", "fecha": m.fecha.isoformat(), "mes": m.mes, "monto": str(m.monto), "descripcion": m.descripcion,
         "categoria_id": str(m.categoria_id), "medio": "tarjeta", "tarjeta_id": str(tarjeta.id), "forma": "contado"}
    d.update(extra)
    return d


def _tarjeta():
    from app.db import db
    from app.models import TarjetaCredito
    t = TarjetaCredito(nombre="Visa", banco="X", cupo_total=1_000_000, dia_cierre=20, dia_vencimiento=5)
    db.session.add(t)
    db.session.commit()
    return t


def test_el_formulario_de_edicion_de_un_gasto_ofrece_pagar_con_tarjeta(client, base):
    _tarjeta()
    m = _gasto_de_cuenta(base)
    html = client.get(f"/movimientos/{m.id}/editar").get_data(as_text=True)
    assert 'name="medio" value="tarjeta"' in html


def test_editar_un_gasto_a_tarjeta_contado_conserva_los_datos_y_no_duplica(client, base):
    from app.models import Movimiento, CompraTarjeta
    t = _tarjeta()
    m = _gasto_de_cuenta(base)
    r = client.post(f"/movimientos/{m.id}/editar", data=_datos_edicion(base, m, t), follow_redirects=True)
    assert "pasó a tarjeta" in r.get_data(as_text=True)
    nuevos = Movimiento.query.filter_by(descripcion="Cena").all()
    assert len(nuevos) == 1
    n = nuevos[0]
    assert (n.tarjeta_id, n.cuenta_id, n.monto, str(n.fecha), n.mes, n.categoria_id) == (
        t.id, None, 30000, "2026-10-03", "2026-09", base["supermercado"].id)
    assert CompraTarjeta.query.count() == 1


def test_editar_un_gasto_a_tarjeta_en_cuotas(client, base):
    from app.models import Movimiento, CompraTarjeta
    t = _tarjeta()
    m = _gasto_de_cuenta(base, monto=90000)
    client.post(f"/movimientos/{m.id}/editar", data=_datos_edicion(base, m, t, forma="cuotas", cuotas="3", valor_cuota="30.000"))
    c = CompraTarjeta.query.one()
    assert (c.num_cuotas, c.monto_total, c.valor_cuota) == (3, 90000, 30000)
    assert Movimiento.query.filter_by(compra_tarjeta_id=c.id).count() == 1


def test_si_falla_la_validacion_el_gasto_original_queda_intacto(client, base):
    from app.models import Movimiento, CompraTarjeta
    t = _tarjeta()
    m = _gasto_de_cuenta(base)
    r = client.post(f"/movimientos/{m.id}/editar", data=_datos_edicion(base, m, t, forma="cuotas", cuotas="1"), follow_redirects=True)
    assert r.status_code == 200
    original = Movimiento.query.get(m.id)
    assert original is not None and original.cuenta_id == base["principal"].id and original.tarjeta_id is None
    assert CompraTarjeta.query.count() == 0


def test_pasar_a_tarjeta_no_cuenta_doble_en_el_disponible(client, base):
    from datetime import date
    from app.services import consultas
    t = _tarjeta()
    m = _gasto_de_cuenta(base, monto=30000)
    m.fecha = date(2026, 10, 3); m.mes = "2026-10"
    from app.db import db
    db.session.commit()
    hoy = date(2026, 10, 17)
    antes = consultas.resumen_mes(hoy, "2026-10")
    antes_total = antes["entrada"].gastado_hasta_hoy + antes["entrada"].comprometido_pendiente
    client.post(f"/movimientos/{m.id}/editar", data=_datos_edicion(base, m, t, mes="2026-10"))
    despues = consultas.resumen_mes(hoy, "2026-10")
    assert despues["entrada"].gastado_hasta_hoy + despues["entrada"].comprometido_pendiente == antes_total
    assert despues["entrada"].gastado_hasta_hoy == antes["entrada"].gastado_hasta_hoy - 30000
    assert despues["tarjetas"].por_pagar == 30000
