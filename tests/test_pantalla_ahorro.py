"""Pantalla Ahorro: cuentas de otros bancos como indicadores; sus movimientos no tocan el disponible."""
from datetime import date

from app.models import Movimiento
from app.services import consultas
from app.services.saldos import saldos_de_cuentas

HOY = date(2026, 10, 17)


def post(client, cuenta, accion, monto="100.000", **extra):
    datos = {"accion": accion, "monto": monto, "fecha": "2026-10-17", "mes": "2026-10"}
    datos.update(extra)
    return client.post(f"/ahorro/cuenta/{cuenta.id}/movimiento", data=datos)


def disponible():
    return consultas.resumen_mes(HOY, "2026-10")["resultado"].disponible_real


def test_la_pantalla_responde_con_y_sin_cuentas(client, base):
    html = client.get("/ahorro/").get_data(as_text=True)
    assert "Ahorro" in html and "Total ahorrado" in html


def test_enviar_desde_la_principal_sube_el_ahorro_y_baja_el_disponible(client, base):
    antes = disponible()
    post(client, base["ahorro"], "enviar")
    s = saldos_de_cuentas()
    assert s[base["ahorro"].id] == 1_100_000 and s[base["principal"].id] == 400_000
    assert Movimiento.query.one().tipo == "transferencia" and disponible() == antes - 100_000


def test_recibir_dinero_directo_sube_el_saldo_pero_no_es_ingreso(client, base):
    antes = disponible()
    post(client, base["ahorro"], "recibir", monto="50.000")
    assert saldos_de_cuentas()[base["ahorro"].id] == 1_050_000
    assert Movimiento.query.one().tipo == "deposito" and disponible() == antes


def test_sacar_baja_el_saldo_pero_no_es_gasto(client, base):
    antes = disponible()
    post(client, base["ahorro"], "sacar", monto="200.000")
    assert saldos_de_cuentas()[base["ahorro"].id] == 800_000
    assert Movimiento.query.one().tipo == "retiro" and disponible() == antes


def test_mover_a_la_cuenta_principal(client, base):
    post(client, base["ahorro"], "devolver", monto="300.000")
    s = saldos_de_cuentas()
    assert s[base["ahorro"].id] == 700_000 and s[base["principal"].id] == 800_000


def test_validaciones_y_pestana_de_historial(client, base):
    assert post(client, base["ahorro"], "enviar", monto="0").status_code == 302
    assert post(client, base["ahorro"], "volar").status_code == 302
    assert Movimiento.query.count() == 0
    post(client, base["ahorro"], "recibir", monto="35.000", descripcion="Reembolso")
    html = client.get(f"/ahorro/?c={base['ahorro'].id}").get_data(as_text=True)
    assert "Reembolso" in html and "+$35.000" in html
    assert "Depósitos en ahorro" in client.get("/movimientos/").get_data(as_text=True)
