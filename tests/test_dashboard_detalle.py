"""El detalle «¿De qué se compone?» del Dashboard suma exactamente las cifras mostradas."""
from datetime import date

from app.db import db
from app.models import GastoProgramado, InstanciaGastoProgramado, Movimiento, TarjetaCredito
from app.services import consultas, tarjetas


def _mov(base, fecha, monto, desc, mes=None, **kw):
    m = Movimiento(fecha=fecha, monto=monto, descripcion=desc, tipo=kw.pop("tipo", "gasto"),
                   mes=mes or f"{fecha.year}-{fecha.month:02d}", **kw)
    db.session.add(m)
    db.session.flush()
    return m


def test_las_partidas_suman_exactamente_las_cifras(client, base):
    hoy = date(2026, 10, 17)
    t = TarjetaCredito(nombre="Visa", banco="X", cupo_total=2_000_000, dia_cierre=20, dia_vencimiento=5)
    db.session.add(t)
    gp = GastoProgramado(nombre="Internet", monto=20000, dia_vencimiento=25, categoria_id=base["internet"].id, tipo="fijo")
    db.session.add(gp)
    db.session.flush()
    cat, cuenta = base["supermercado"].id, base["principal"].id
    _mov(base, date(2026, 10, 3), 15000, "Súper", cuenta_id=cuenta, categoria_id=cat)
    _mov(base, date(2026, 10, 9), 30000, "Compra tarjeta", tarjeta_id=t.id, categoria_id=cat)       # ciclo abierto: por pagar
    _mov(base, date(2026, 10, 10), 12000, "Otra compra", tarjeta_id=t.id, categoria_id=cat)
    _mov(base, date(2026, 9, 1), 50000, "Compra de septiembre", tarjeta_id=t.id, categoria_id=cat)  # ciclo ya cerrado
    _mov(base, date(2026, 10, 12), 20000, "Pago anticipado", tipo="pago_tarjeta", cuenta_id=cuenta, tarjeta_id=t.id, tipo_pago="anticipado")
    _mov(base, date(2026, 10, 14), 70000, "Pago facturación", tipo="pago_tarjeta", cuenta_id=cuenta, tarjeta_id=t.id, tipo_pago="facturacion")
    db.session.add(InstanciaGastoProgramado(gasto_programado_id=gp.id, mes="2026-10", monto_estimado=20000, estado="pendiente"))
    db.session.commit()
    for mes in ("2026-10", "2026-09", "2026-11"):
        resumen = consultas.resumen_mes(hoy, mes)["entrada"]
        partidas = consultas.partidas_de_cifras(hoy, mes)
        assert sum(p["monto"] for p in partidas["gastado"]) == resumen.gastado_hasta_hoy, mes
        assert sum(p["monto"] for p in partidas["comprometido"]) == resumen.comprometido_pendiente, mes
    html = client.get("/?mes=2026-10").get_data(as_text=True)
    assert "¿De qué se compone?" in html and "Compra tarjeta" in html and "Internet (programado)" in html


def test_pago_que_cubre_compra_de_mes_anterior_no_entra_y_se_ve_solo_lo_que_suma(client, base):
    hoy = date(2026, 10, 17)
    t = TarjetaCredito(nombre="Visa", banco="X", cupo_total=1_000_000)  # sin día de cierre: nada caduca
    db.session.add(t)
    db.session.flush()
    _mov(base, date(2026, 9, 20), 40000, "Compra sept", tarjeta_id=t.id, categoria_id=base["supermercado"].id)
    _mov(base, date(2026, 10, 5), 25000, "Pago", tipo="pago_tarjeta", cuenta_id=base["principal"].id, tarjeta_id=t.id, tipo_pago="anticipado")
    db.session.commit()
    resumen = consultas.resumen_mes(hoy, "2026-10")["entrada"]
    partidas = consultas.partidas_de_cifras(hoy, "2026-10")
    assert sum(p["monto"] for p in partidas["gastado"]) == resumen.gastado_hasta_hoy == 0
    assert not any(p["anterior"] for p in partidas["gastado"] + partidas["comprometido"])
