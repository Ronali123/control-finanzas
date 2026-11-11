"""Pagar un gasto programado con tarjeta de crédito: cuenta en su categoría y queda «por pagar con tarjeta»."""
from datetime import date

from app.db import db
from app.models import CompraTarjeta, GastoProgramado, InstanciaGastoProgramado, Movimiento, TarjetaCredito
from app.services import consultas, programados, tarjetas
from tests.conftest import HOY


def preparar(base, monto=12_990):
    tarjeta = TarjetaCredito(nombre="Mastercard", banco="Itaú", cupo_total=1_500_000, dia_cierre=27, dia_vencimiento=10)
    gp = GastoProgramado(nombre="Netflix", categoria_id=base["internet"].id, tipo="fijo", monto=monto, dia_vencimiento=15)
    db.session.add_all([tarjeta, gp])
    db.session.commit()
    programados.generar_instancias("2026-10")
    return tarjeta, gp, InstanciaGastoProgramado.query.one()


def test_pagar_con_tarjeta_crea_el_gasto_en_su_categoria_sin_tocar_cuentas(base):
    tarjeta, _, inst = preparar(base)
    mov = programados.pagar_instancia(inst, 12_990, date(2026, 10, 10), tarjeta_id=tarjeta.id)
    assert (mov.tipo, mov.monto, mov.categoria_id, mov.tarjeta_id, mov.cuenta_id) == (
        "gasto", 12_990, base["internet"].id, tarjeta.id, None)
    assert mov.compra_tarjeta_id is not None and mov.mes == "2026-10"
    assert inst.estado == "pagado" and inst.movimiento_id == mov.id
    assert CompraTarjeta.query.one().monto_total == 12_990


def test_el_gasto_con_tarjeta_aparece_en_su_categoria_y_queda_por_pagar(base):
    tarjeta, _, inst = preparar(base)
    programados.pagar_instancia(inst, 12_990, date(2026, 10, 10), tarjeta_id=tarjeta.id)
    por_categoria = {f["nombre"]: f["total"] for f in consultas.gastos_del_mes("2026-10")}
    assert por_categoria["Internet"] == 12_990
    mes = tarjetas.tarjetas_del_mes("2026-10", HOY)
    assert (mes.cargos, mes.por_pagar, mes.pagado) == (12_990, 12_990, 0)
    assert tarjetas.resumen_cupo(tarjeta)["utilizado_estimado"] == 12_990


def test_lo_cargado_a_la_tarjeta_baja_el_disponible_sin_contarse_como_pagado(base):
    tarjeta, _, inst = preparar(base)
    antes = consultas.resumen_mes(HOY)
    programados.pagar_instancia(inst, 12_990, date(2026, 10, 10), tarjeta_id=tarjeta.id)
    despues = consultas.resumen_mes(HOY)
    # el estimado pendiente se cambia por «por pagar con tarjeta»: el disponible queda igual (sin doble conteo)
    assert despues["entrada"].comprometido_pendiente == antes["entrada"].comprometido_pendiente
    assert despues["entrada"].gastado_hasta_hoy == antes["entrada"].gastado_hasta_hoy
    assert despues["resultado"].disponible_real == antes["resultado"].disponible_real


def test_deshacer_un_pago_con_tarjeta_borra_el_cargo_y_la_compra(base):
    tarjeta, _, inst = preparar(base)
    programados.pagar_instancia(inst, 12_990, date(2026, 10, 10), tarjeta_id=tarjeta.id)
    programados.deshacer_pago(inst)
    assert inst.estado == "pendiente" and inst.movimiento_id is None
    assert Movimiento.query.count() == 0 and CompraTarjeta.query.count() == 0


def test_no_se_puede_pagar_con_cuenta_y_tarjeta_a_la_vez(base):
    tarjeta, _, inst = preparar(base)
    try:
        programados.pagar_instancia(inst, 12_990, date(2026, 10, 10), base["principal"].id, tarjeta.id)
    except programados.ErrorNegocio:
        pass
    else:
        raise AssertionError("debió rechazar")
    assert inst.estado == "pendiente"


def test_ruta_pagar_con_tarjeta_y_con_cuenta(client, base):
    tarjeta, _, inst = preparar(base)
    r = client.post(f"/programados/instancia/{inst.id}/pagar", data={
        "monto_real": "12990", "fecha": "2026-10-10", "medio": f"t:{tarjeta.id}"}, follow_redirects=True)
    assert r.status_code == 200 and "cargado a la tarjeta" in r.get_data(as_text=True)
    assert Movimiento.query.one().tarjeta_id == tarjeta.id
    client.post(f"/programados/instancia/{inst.id}/deshacer")
    # la forma antigua (cuenta_id suelto) sigue funcionando
    client.post(f"/programados/instancia/{inst.id}/pagar", data={
        "monto_real": "12990", "fecha": "2026-10-10", "cuenta_id": str(base["principal"].id)})
    assert Movimiento.query.one().cuenta_id == base["principal"].id


def test_ruta_pagar_sin_medio_da_error(client, base):
    _, _, inst = preparar(base)
    r = client.post(f"/programados/instancia/{inst.id}/pagar", data={"monto_real": "12990", "fecha": "2026-10-10"},
                    follow_redirects=True)
    assert "elige una cuenta o una tarjeta" in r.get_data(as_text=True)
    assert Movimiento.query.count() == 0


def test_el_gasto_programado_recuerda_la_tarjeta_como_medio_habitual(client, base):
    tarjeta = TarjetaCredito(nombre="Mastercard", banco="Itaú", cupo_total=1_000_000, dia_cierre=27)
    db.session.add(tarjeta)
    db.session.commit()
    r = client.post("/programados/nuevo", data={
        "nombre": "Spotify", "tipo": "fijo", "categoria_id": str(base["internet"].id), "monto": "5990",
        "dia_vencimiento": "5", "medio": f"t:{tarjeta.id}"})
    assert r.status_code == 302
    gp = GastoProgramado.query.filter_by(nombre="Spotify").one()
    assert (gp.tarjeta_id, gp.cuenta_id) == (tarjeta.id, None)
    html = client.get(f"/programados/{gp.id}/editar").get_data(as_text=True)
    assert f'value="t:{tarjeta.id}" selected' in html
    lista = client.get("/programados/").get_data(as_text=True)
    assert f'data-medio="t:{tarjeta.id}"' in lista and "💳 Mastercard" in lista
