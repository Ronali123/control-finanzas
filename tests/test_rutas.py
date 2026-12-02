"""Las rutas responden y los formularios validan (flujos completos con el cliente de pruebas)."""
from datetime import date

import pytest

from app.db import db
from app.models import Credito, GastoProgramado, InstanciaGastoProgramado, Movimiento


RUTAS = ["/", "/movimientos/", "/movimientos/nuevo", "/movimientos/nuevo?tipo=transferencia", "/programados/",
         "/configuracion/", "/configuracion/cuentas", "/configuracion/categorias", "/configuracion/tarjetas",
         "/configuracion/creditos", "/configuracion/ingresos", "/configuracion/parametros"]


@pytest.mark.parametrize("ruta", RUTAS)
def test_las_paginas_responden_sin_datos(client, ruta):
    assert client.get(ruta, follow_redirects=True).status_code == 200


@pytest.mark.parametrize("ruta", RUTAS)
def test_las_paginas_responden_con_datos(client, base, ruta):
    assert client.get(ruta, follow_redirects=True).status_code == 200


def test_el_dashboard_muestra_disponible_y_por_dia(client, base):
    html = client.get("/").get_data(as_text=True)
    assert "Disponible real" in html and "Saldo en banco" in html and "Disponible por día" in html
    assert "$1.800.000" in html  # el sueldo esperado


def test_seccion_inexistente_da_404(client):
    assert client.get("/configuracion/inventada").status_code == 404


def datos_gasto(base, **cambios):
    datos = {"tipo": "gasto", "fecha": "2026-10-10", "monto": "12.500", "categoria_id": base["supermercado"].id,
             "cuenta_id": base["principal"].id, "descripcion": "Pan"}
    datos.update(cambios)
    return datos


def test_crear_gasto(client, base):
    r = client.post("/movimientos/nuevo", data=datos_gasto(base), follow_redirects=True)
    assert r.status_code == 200
    m = Movimiento.query.one()
    assert (m.tipo, m.monto, m.descripcion, m.fecha) == ("gasto", 12_500, "Pan", date(2026, 10, 10))


@pytest.mark.parametrize("cambios, mensaje", [
    ({"monto": "0"}, "mayor a 0"),
    ({"monto": "-100"}, "entero positivo"),
    ({"monto": ""}, "ingresa un monto"),
    ({"fecha": "2026-13-45"}, "fecha inválida"),
    ({"fecha": "2026-10-25"}, "no puede ser futuro"),
    ({"categoria_id": ""}, "Categoría"),
    ({"cuenta_id": "999"}, "Cuenta"),
])
def test_gasto_con_datos_invalidos_no_se_guarda(client, base, cambios, mensaje):
    r = client.post("/movimientos/nuevo", data=datos_gasto(base, **cambios))
    assert mensaje in r.get_data(as_text=True)
    assert Movimiento.query.count() == 0


def test_transferencia_entre_cuentas_distintas(client, base):
    datos = {"tipo": "transferencia", "fecha": "2026-10-10", "monto": "100.000", "cuenta_id": base["principal"].id,
             "cuenta_destino_id": base["ahorro"].id}
    client.post("/movimientos/nuevo", data=datos)
    m = Movimiento.query.one()
    assert m.tipo == "transferencia" and m.categoria_id is None


def test_transferencia_a_la_misma_cuenta_se_rechaza(client, base):
    datos = {"tipo": "transferencia", "fecha": "2026-10-10", "monto": "100.000", "cuenta_id": base["principal"].id,
             "cuenta_destino_id": base["principal"].id}
    r = client.post("/movimientos/nuevo", data=datos)
    assert "distintas" in r.get_data(as_text=True)
    assert Movimiento.query.count() == 0


def test_registro_rapido_usa_la_fecha_de_hoy(client, base):
    client.post("/movimientos/rapido", data={"monto": "5.990", "categoria_id": base["supermercado"].id,
                                             "cuenta_id": base["principal"].id}, follow_redirects=True)
    m = Movimiento.query.one()
    assert m.fecha == date(2026, 10, 17) and m.monto == 5_990 and m.descripcion == "Supermercado"


def test_editar_y_eliminar_movimiento(client, base):
    client.post("/movimientos/nuevo", data=datos_gasto(base))
    m = Movimiento.query.one()
    client.post(f"/movimientos/{m.id}/editar", data=datos_gasto(base, monto="20.000"))
    assert db.session.get(Movimiento, m.id).monto == 20_000
    client.post(f"/movimientos/{m.id}/eliminar")
    assert Movimiento.query.count() == 0


def test_flujo_de_gasto_fijo_crear_pagar_y_deshacer(client, base):
    client.post("/programados/nuevo", data={"nombre": "Internet", "categoria_id": base["internet"].id, "monto": "24.990",
                                             "dia_vencimiento": "10", "cuenta_id": base["principal"].id})
    assert GastoProgramado.query.count() == 1
    inst = InstanciaGastoProgramado.query.one()
    assert inst.estado == "pendiente"

    client.post(f"/programados/instancia/{inst.id}/pagar", data={"monto_real": "26.000", "fecha": "2026-10-10",
                                                                  "cuenta_id": base["principal"].id})
    assert (inst.estado, inst.monto_real) == ("pagado", 26_000)
    assert Movimiento.query.count() == 1

    client.post(f"/programados/instancia/{inst.id}/deshacer")
    assert inst.estado == "pendiente" and Movimiento.query.count() == 0


def test_borrar_el_movimiento_de_un_pago_programado_lo_deja_pendiente(client, base):
    client.post("/programados/nuevo", data={"nombre": "Internet", "categoria_id": base["internet"].id, "monto": "24.990",
                                             "dia_vencimiento": "10", "cuenta_id": base["principal"].id})
    inst = InstanciaGastoProgramado.query.one()
    client.post(f"/programados/instancia/{inst.id}/pagar", data={"monto_real": "24.990", "fecha": "2026-10-10",
                                                                  "cuenta_id": base["principal"].id})
    mov = Movimiento.query.one()
    client.post(f"/movimientos/{mov.id}/eliminar")
    assert inst.estado == "pendiente" and Movimiento.query.count() == 0


def test_pago_con_monto_invalido_o_fecha_futura_se_rechaza(client, base):
    client.post("/programados/nuevo", data={"nombre": "Internet", "categoria_id": base["internet"].id, "monto": "24.990",
                                             "dia_vencimiento": "10", "cuenta_id": base["principal"].id})
    inst = InstanciaGastoProgramado.query.one()
    for datos in ({"monto_real": "0", "fecha": "2026-10-10"}, {"monto_real": "24.990", "fecha": "2026-12-01"}):
        client.post(f"/programados/instancia/{inst.id}/pagar", data={**datos, "cuenta_id": base["principal"].id})
    assert inst.estado == "pendiente" and Movimiento.query.count() == 0


def test_marcar_el_sueldo_como_recibido(client, base):
    client.post(f"/movimientos/ingreso-programado/{base['sueldo'].id}/recibir", data={"monto": "1.800.000"})
    m = Movimiento.query.one()
    assert (m.tipo, m.monto, m.ingreso_programado_id) == ("ingreso", 1_800_000, base["sueldo"].id)
    assert "Ingresos esperados" not in client.get("/").get_data(as_text=True)


def test_crear_credito_genera_su_cuota_como_gasto_programado(client, base):
    r = client.post("/configuracion/creditos/guardar", data={
        "nombre": "Hipotecario", "tipo": "hipotecario", "acreedor": "Itaú", "moneda": "UF", "cuota": "12,5",
        "dia_vencimiento": "5", "cuotas_total": "240", "cuotas_pagadas": "36", "saldo": "38.000.000",
        "cuenta_id": base["principal"].id}, follow_redirects=True)
    assert r.status_code == 200
    credito = Credito.query.one()
    assert credito.cuota == 125_000 and credito.gasto_programado.activo
    assert InstanciaGastoProgramado.query.count() == 1


def test_credito_invalido_no_se_guarda(client, base):
    r = client.post("/configuracion/creditos/guardar", data={
        "nombre": "X", "tipo": "consumo", "moneda": "CLP", "cuota": "0", "dia_vencimiento": "5",
        "cuotas_total": "12", "cuotas_pagadas": "20", "saldo": "0"})
    assert Credito.query.count() == 0
    assert "mayor a 0" in r.get_data(as_text=True)


def test_agregar_y_eliminar_cuenta_desde_configuracion(client, base):
    client.post("/configuracion/cuentas/guardar", data={"nombre": "Tenpo", "banco": "Tenpo", "tipo": "ahorro", "saldo_inicial": "0"})
    from app.models import Cuenta
    nueva = Cuenta.query.filter_by(nombre="Tenpo").one()
    client.post(f"/configuracion/cuentas/{nueva.id}/eliminar")
    assert Cuenta.query.filter_by(nombre="Tenpo").first() is None


def test_agregar_tarjeta_de_credito(client, base):
    client.post("/configuracion/tarjetas/guardar", data={"nombre": "Itaú Mastercard", "banco": "Itaú", "cupo_total": "1.500.000",
                                                         "dia_cierre": "20", "dia_vencimiento": "5", "tasa": "2,1"})
    from app.models import TarjetaCredito
    t = TarjetaCredito.query.one()
    assert (t.cupo_total, t.dia_cierre) == (0, 20)       # el cupo se define en la pantalla Tarjetas
    client.post(f"/configuracion/tarjetas/{t.id}/eliminar")
    assert TarjetaCredito.query.count() == 0


def test_parametros_guardan_ahorro_y_uf(client, base):
    client.post("/configuracion/parametros/guardar", data={"ahorro_mensual": "150.000", "valor_uf": "39.123,45"})
    from app.services import ajustes
    assert ajustes.ahorro_mensual() == 150_000 and ajustes.valor_uf() == 3_912_345


# --- íconos en las acciones y modal de pago -------------------------------------------------------

def _gasto_fijo(client, base):
    client.post("/programados/nuevo", data={"nombre": "Internet", "categoria_id": base["internet"].id, "monto": "24.990",
                                             "dia_vencimiento": "10", "cuenta_id": base["principal"].id})
    return InstanciaGastoProgramado.query.one()


def test_pagar_abre_la_confirmacion_dentro_de_la_fila(client, base):
    """Maqueta A: el pago se confirma en una fila nueva bajo la del gasto (plantilla compartida + programados.js)."""
    inst = _gasto_fijo(client, base)
    html = client.get("/programados/").get_data(as_text=True)
    assert '<template id="plantilla-pago"' in html and "<dialog" not in html.split("</main>")[0]
    assert f'data-url="/programados/instancia/{inst.id}/pagar"' in html
    assert 'data-monto="24.990"' in html and 'js/programados.js' in html
    assert "Pendiente del mes" in html and "Total del mes (estimado)" in html


@pytest.mark.parametrize("ruta, etiquetas", [
    ("/movimientos/", ['aria-label="Eliminar"']),
    ("/programados/", ['aria-label="Pagar Internet"', 'aria-label="Editar"', 'aria-label="Eliminar"']),
    ("/configuracion/cuentas", ['aria-label="Editar"', 'aria-label="Eliminar"']),
])
def test_las_acciones_por_registro_son_iconos_con_etiqueta_accesible(client, base, ruta, etiquetas):
    _gasto_fijo(client, base)
    client.post("/movimientos/nuevo", data=datos_gasto(base))
    html = client.get(ruta).get_data(as_text=True)
    for etiqueta in etiquetas:
        assert etiqueta in html, etiqueta
    assert 'class="btn-icono' in html and '<svg class="ico"' in html
    assert ">Eliminar</button>" not in html and ">Editar</a>" not in html      # ya no hay botones de texto


def test_deshacer_pago_y_marcar_recibido_tambien_son_iconos(client, base):
    inst = _gasto_fijo(client, base)
    client.post(f"/programados/instancia/{inst.id}/pagar", data={"monto_real": "24.990", "fecha": "2026-10-10",
                                                                  "cuenta_id": base["principal"].id})
    assert 'aria-label="Deshacer pago"' in client.get("/programados/").get_data(as_text=True)
    assert 'aria-label="Marcar como recibido"' in client.get("/").get_data(as_text=True)
