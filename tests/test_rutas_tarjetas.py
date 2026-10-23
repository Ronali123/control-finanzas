"""Pantalla de tarjetas, formularios con «Pagar con» y migración de bases antiguas."""
from datetime import date

import pytest
from sqlalchemy import create_engine, inspect, text

from app.db import db
from app.migraciones import COLUMNAS_NUEVAS, migrar
from app.models import CompraTarjeta, EstadoCuentaTarjeta, Movimiento, TarjetaCredito
from app.services import tarjetas


@pytest.fixture
def tarjeta(base):
    t = TarjetaCredito(nombre="Mastercard", banco="Itaú", cupo_total=1_500_000, tasa_interes_mensual=210)
    db.session.add(t)
    db.session.commit()
    for desde, hasta, pagar in [(date(2026, 8, 21), date(2026, 9, 20), date(2026, 10, 5)),
                                (date(2026, 9, 21), date(2026, 10, 20), date(2026, 11, 5)),
                                (date(2026, 10, 21), date(2026, 11, 20), date(2026, 12, 5))]:
        tarjetas.guardar_periodo(t, desde, hasta, pagar)
    return t


def gasto(base, tarjeta, **cambios):
    datos = {"tipo": "gasto", "fecha": "2026-10-10", "monto": "90.000", "categoria_id": base["supermercado"].id,
             "medio": "tarjeta", "tarjeta_id": tarjeta.id, "forma": "contado", "descripcion": "Compra"}
    datos.update(cambios)
    return datos


# --- páginas ----------------------------------------------------------------------------------

def test_la_pantalla_de_tarjetas_responde_con_y_sin_datos(client, base):
    assert client.get("/tarjetas/").status_code == 200


def test_la_pantalla_muestra_los_montos_y_las_fechas(client, base, tarjeta):
    client.post("/movimientos/nuevo", data=gasto(base, tarjeta, monto="120.000", forma="cuotas", cuotas="3", valor_cuota="40.000"))
    html = client.get("/tarjetas/").get_data(as_text=True)
    assert "Pagar sin intereses" in html and "Periodos de facturación" in html
    assert "20/10/2026" in html and "05/11/2026" in html          # corte y «pagar hasta»
    assert "Cuotas de los próximos 12 meses" in html
    assert "no recomendado" in html.lower() or "Pago mínimo" in html


def test_el_dashboard_muestra_el_bloque_de_pagar_sin_intereses(client, base, tarjeta):
    html = client.get("/").get_data(as_text=True)
    assert "Pagar la tarjeta sin intereses" in html and "Mastercard" in html


# --- registrar compras desde el formulario de gasto ---------------------------------------------

def test_compra_al_contado_con_tarjeta_desde_el_formulario(client, base, tarjeta):
    r = client.post("/movimientos/nuevo", data=gasto(base, tarjeta), follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "Compra con tarjeta registrada" in html and "20/10/2026" in html and "05/11/2026" in html
    compra = CompraTarjeta.query.one()
    assert (compra.monto_total, compra.num_cuotas, compra.tarjeta_id) == (90_000, 1, tarjeta.id)
    assert Movimiento.query.one().cuenta_id is None


def test_compra_en_cuotas_desde_el_registro_rapido(client, base, tarjeta):
    client.post("/movimientos/rapido", data={"monto": "120.000", "categoria_id": base["supermercado"].id, "medio": "tarjeta",
                                             "tarjeta_id": tarjeta.id, "forma": "cuotas", "cuotas": "3", "valor_cuota": "40.000"})
    compra = CompraTarjeta.query.one()
    assert (compra.num_cuotas, compra.valor_cuota, compra.fecha) == (3, 40_000, HOY_TEST)


HOY_TEST = date(2026, 10, 17)


def test_si_no_se_indica_el_valor_de_la_cuota_se_reparte_en_partes_iguales(client, base, tarjeta):
    client.post("/movimientos/nuevo", data=gasto(base, tarjeta, monto="120.000", forma="cuotas", cuotas="4"))
    assert CompraTarjeta.query.one().valor_cuota == 30_000


@pytest.mark.parametrize("cambios, mensaje", [
    ({"forma": "cuotas", "cuotas": "1"}, "entre 2 y 60"),
    ({"forma": "cuotas", "cuotas": "abc"}, "número entero"),
    ({"forma": "cuotas", "cuotas": "3", "valor_cuota": "-5"}, "entero positivo"),
    ({"forma": "mensual"}, "Forma de pago"),
    ({"tarjeta_id": "999"}, "elige una tarjeta"),
    ({"monto": "0"}, "mayor a 0"),
    ({"fecha": "2026-12-01"}, "no puede ser futuro"),
    ({"categoria_id": ""}, "Categoría"),
])
def test_compra_con_tarjeta_invalida_no_se_guarda(client, base, tarjeta, cambios, mensaje):
    r = client.post("/movimientos/nuevo", data=gasto(base, tarjeta, **cambios))
    assert mensaje in r.get_data(as_text=True)
    assert CompraTarjeta.query.count() == 0 and Movimiento.query.count() == 0


def test_pagar_con_cuenta_sigue_funcionando_sin_tarjetas(client, base):
    client.post("/movimientos/nuevo", data={"tipo": "gasto", "fecha": "2026-10-10", "monto": "5.000",
                                            "categoria_id": base["supermercado"].id, "cuenta_id": base["principal"].id})
    assert Movimiento.query.one().cuenta_id == base["principal"].id


def test_el_gasto_con_tarjeta_aparece_en_movimientos_y_no_se_edita(client, base, tarjeta):
    client.post("/movimientos/nuevo", data=gasto(base, tarjeta))
    mov = Movimiento.query.one()
    assert "💳" in client.get("/movimientos/").get_data(as_text=True) or "Mastercard" in client.get("/movimientos/").get_data(as_text=True)
    r = client.get(f"/movimientos/{mov.id}/editar")
    assert r.status_code == 302                                    # se bloquea y vuelve al listado


def test_borrar_el_movimiento_de_una_compra_borra_la_compra_completa(client, base, tarjeta):
    client.post("/movimientos/nuevo", data=gasto(base, tarjeta, monto="120.000", forma="cuotas", cuotas="3", valor_cuota="40.000"))
    mov = Movimiento.query.one()
    client.post(f"/movimientos/{mov.id}/eliminar")
    assert CompraTarjeta.query.count() == 0 and Movimiento.query.count() == 0


# --- acciones de la pantalla de tarjetas --------------------------------------------------------

def test_cargar_un_periodo_nuevo(client, base, tarjeta):
    client.post(f"/tarjetas/{tarjeta.id}/periodo", data={"desde": "2026-11-21", "hasta": "2026-12-20", "pagar_hasta": "2027-01-05"})
    assert EstadoCuentaTarjeta.query.filter_by(tarjeta_id=tarjeta.id).count() == 4


def test_periodo_con_fechas_invalidas_se_rechaza(client, base, tarjeta):
    r = client.post(f"/tarjetas/{tarjeta.id}/periodo", data={"desde": "2026-12-20", "hasta": "2026-11-21", "pagar_hasta": "2027-01-05"},
                    follow_redirects=True)
    assert "posterior" in r.get_data(as_text=True)
    assert EstadoCuentaTarjeta.query.count() == 3


def test_ingresar_los_datos_reales_del_estado(client, base, tarjeta):
    sep = EstadoCuentaTarjeta.query.filter_by(tarjeta_id=tarjeta.id).order_by(EstadoCuentaTarjeta.fecha_cierre).first()
    client.post(f"/tarjetas/periodo/{sep.id}/real", data={"monto_facturado": "200.000", "pago_minimo": "40.000", "pago_total": "650.000",
                                                         "intereses": "3.000", "comisiones": "1.500", "cupo_utilizado": "700.000",
                                                         "cupo_disponible": "800.000"})
    assert (sep.monto_facturado, sep.pago_minimo, sep.pago_total, sep.intereses, sep.comisiones) == (200_000, 40_000, 650_000, 3_000, 1_500)
    assert Movimiento.query.filter_by(tipo="gasto").one().monto == 4_500


def test_datos_reales_invalidos_no_se_guardan(client, base, tarjeta):
    sep = EstadoCuentaTarjeta.query.filter_by(tarjeta_id=tarjeta.id).first()
    r = client.post(f"/tarjetas/periodo/{sep.id}/real", data={"monto_facturado": "100.000", "pago_minimo": "150.000"}, follow_redirects=True)
    assert "mínimo no puede superar" in r.get_data(as_text=True)
    assert sep.monto_facturado is None


def test_pagar_la_tarjeta_desde_la_cuenta_principal(client, base, tarjeta):
    sep = EstadoCuentaTarjeta.query.filter_by(tarjeta_id=tarjeta.id).order_by(EstadoCuentaTarjeta.fecha_cierre).first()
    client.post(f"/tarjetas/periodo/{sep.id}/real", data={"monto_facturado": "200.000", "pago_minimo": "40.000"})
    r = client.post(f"/tarjetas/{tarjeta.id}/pagar", data={"estado_id": sep.id, "monto": "200.000", "cuenta_id": base["principal"].id,
                                                          "fecha": "2026-10-04"}, follow_redirects=True)
    assert "no es un gasto nuevo" in r.get_data(as_text=True)
    pago = Movimiento.query.filter_by(tipo="pago_tarjeta").one()
    assert (pago.monto, pago.cuenta_id, pago.estado_cuenta_id) == (200_000, base["principal"].id, sep.id)


def test_pagar_solo_el_minimo_avisa_del_interes(client, base, tarjeta):
    sep = EstadoCuentaTarjeta.query.filter_by(tarjeta_id=tarjeta.id).order_by(EstadoCuentaTarjeta.fecha_cierre).first()
    client.post(f"/tarjetas/periodo/{sep.id}/real", data={"monto_facturado": "200.000", "pago_minimo": "40.000"})
    r = client.post(f"/tarjetas/{tarjeta.id}/pagar", data={"estado_id": sep.id, "monto": "40.000", "cuenta_id": base["principal"].id,
                                                          "fecha": "2026-10-04"}, follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "quedan $160.000 sin pagar" in html and "intereses" in html


@pytest.mark.parametrize("datos, mensaje", [
    ({"monto": "0"}, "mayor a 0"),
    ({"monto": "5.000", "fecha": "2026-12-01"}, "no puede ser futura"),
    ({"monto": "5.000", "cuenta_id": "999"}, "elige una cuenta"),
    ({"monto": "5.000", "estado_id": "999"}, "opción inválida"),
])
def test_pago_de_tarjeta_invalido_no_se_guarda(client, base, tarjeta, datos, mensaje):
    form = {"monto": "5.000", "cuenta_id": base["principal"].id, "fecha": "2026-10-10"}
    form.update(datos)
    r = client.post(f"/tarjetas/{tarjeta.id}/pagar", data=form, follow_redirects=True)
    assert mensaje in r.get_data(as_text=True)
    assert Movimiento.query.filter_by(tipo="pago_tarjeta").count() == 0


def test_registrar_un_avance(client, base, tarjeta):
    client.post(f"/tarjetas/{tarjeta.id}/avance", data={"monto": "100.000", "cuotas": "2", "valor_cuota": "52.000",
                                                        "cuenta_id": base["ahorro"].id, "fecha": "2026-10-10"})
    avance = CompraTarjeta.query.one()
    assert avance.tipo == "avance" and avance.cuenta_destino_id == base["ahorro"].id
    assert Movimiento.query.one().tipo == "avance"


def test_eliminar_una_compra_desde_tarjetas(client, base, tarjeta):
    client.post("/movimientos/nuevo", data=gasto(base, tarjeta))
    compra = CompraTarjeta.query.one()
    client.post(f"/tarjetas/compra/{compra.id}/eliminar")
    assert CompraTarjeta.query.count() == 0 and Movimiento.query.count() == 0


def test_configuracion_guarda_las_tasas_y_el_cae_por_modalidad(client, base):
    client.post("/configuracion/tarjetas/guardar", data={
        "nombre": "Visa", "banco": "BCI", "cupo_total": "2.000.000", "cupo_utilizado_inicial": "300.000",
        "dia_cierre": "20", "dia_vencimiento": "5", "tasa": "2,1", "cae_rotativo": "28,3", "tasa_cuotas": "1,9",
        "cae_cuotas": "25,1", "tasa_avance": "2,4", "cae_avance": "32,8"})
    t = TarjetaCredito.query.one()
    assert (t.tasa_interes_mensual, t.cae_rotativo, t.tasa_cuotas, t.cae_cuotas, t.tasa_avance, t.cae_avance) == (210, 2830, 190, 2510, 240, 3280)
    assert t.cupo_utilizado_inicial == 300_000
    html = client.get("/configuracion/tarjetas").get_data(as_text=True)
    assert "CAE 28,3 %" in html


def test_tarjeta_con_historial_se_archiva_en_vez_de_borrarse(client, base, tarjeta):
    client.post("/movimientos/nuevo", data=gasto(base, tarjeta))
    client.post(f"/configuracion/tarjetas/{tarjeta.id}/eliminar")
    assert db.session.get(TarjetaCredito, tarjeta.id).activa is False
    r = client.get("/movimientos/nuevo").get_data(as_text=True)
    assert "Mastercard" not in r                                       # ya no se ofrece al registrar


# --- migración de bases antiguas ----------------------------------------------------------------

def test_migrar_agrega_las_columnas_nuevas_sin_perder_datos(tmp_path):
    motor = create_engine(f"sqlite:///{tmp_path / 'antigua.db'}")
    with motor.begin() as c:
        c.execute(text("CREATE TABLE tarjeta_credito (id INTEGER PRIMARY KEY, nombre VARCHAR(80) NOT NULL, banco VARCHAR(80), "
                       "cupo_total INTEGER NOT NULL, dia_cierre INTEGER, dia_vencimiento INTEGER, tasa_interes_mensual INTEGER, "
                       "activa BOOLEAN NOT NULL)"))
        c.execute(text("CREATE TABLE movimiento (id INTEGER PRIMARY KEY, fecha DATE NOT NULL, monto INTEGER NOT NULL, "
                       "descripcion VARCHAR(200) NOT NULL, tipo VARCHAR(14) NOT NULL, tarjeta_id INTEGER)"))
        c.execute(text("INSERT INTO tarjeta_credito VALUES (1, 'Itaú Mastercard', 'Itaú', 1500000, 20, 5, 210, 1)"))
        c.execute(text("INSERT INTO movimiento VALUES (1, '2026-10-10', 5000, 'Pan', 'gasto', NULL)"))
    agregadas = migrar(motor)
    assert "tarjeta_credito.tasa_cuotas" in agregadas and "movimiento.estado_cuenta_id" in agregadas
    for tabla, columnas in {k: v for k, v in COLUMNAS_NUEVAS.items() if k in ("tarjeta_credito", "movimiento")}.items():
        presentes = {c["name"] for c in inspect(motor).get_columns(tabla)}
        assert set(columnas) <= presentes
    with motor.connect() as c:
        fila = c.execute(text("SELECT nombre, cupo_total, tasa_interes_mensual, cupo_utilizado_inicial FROM tarjeta_credito")).one()
        assert tuple(fila) == ("Itaú Mastercard", 1_500_000, 210, 0)       # los datos viejos intactos
        assert c.execute(text("SELECT descripcion FROM movimiento")).scalar() == "Pan"
    assert migrar(motor) == []                                            # repetirla no hace nada


# --- el aviso explica a dónde fue el pago ---------------------------------------------------------

def _pagar(client, base, tarjeta, monto, fecha="2026-10-17"):
    return client.post(f"/tarjetas/{tarjeta.id}/pagar", data={"monto": monto, "cuenta_id": base["principal"].id, "fecha": fecha},
                       follow_redirects=True).get_data(as_text=True)


def test_el_aviso_dice_que_el_pago_paso_de_por_pagar_a_gastado(client, base, tarjeta):
    client.post("/movimientos/nuevo", data=gasto(base, tarjeta, fecha="2026-10-17", monto="50.000"))
    html = _pagar(client, base, tarjeta, "50.000")
    assert "$50.000 pasaron de «por pagar con tarjeta» a gastado" in html and "tu disponible no cambia" in html


def test_el_aviso_dice_cuando_el_pago_cubrio_compras_de_meses_anteriores(client, base, tarjeta):
    client.post("/movimientos/nuevo", data=gasto(base, tarjeta, fecha="2026-09-10", monto="90.000"))
    html = _pagar(client, base, tarjeta, "90.000")
    assert "$90.000 cubrieron compras de meses anteriores" in html and "tu disponible no cambia" in html


def test_el_aviso_dice_cuando_el_pago_si_baja_el_disponible(client, base, tarjeta):
    tarjeta.cupo_utilizado_inicial = 180_000
    db.session.commit()
    html = _pagar(client, base, tarjeta, "100.000")
    assert "$100.000 corresponden a deuda anterior a la app" in html and "sí baja tu disponible" in html


def test_un_pago_mixto_se_reparte_en_el_aviso(client, base, tarjeta):
    client.post("/movimientos/nuevo", data=gasto(base, tarjeta, fecha="2026-09-10", monto="40.000"))     # septiembre
    client.post("/movimientos/nuevo", data=gasto(base, tarjeta, fecha="2026-10-17", monto="50.000"))     # octubre
    html = _pagar(client, base, tarjeta, "90.000")
    assert "$40.000 cubrieron compras de meses anteriores" in html
    assert "$50.000 pasaron de «por pagar con tarjeta» a gastado" in html


def test_con_deuda_inicial_el_aviso_dice_que_pagar_la_compra_no_cambia_el_disponible(client, base, tarjeta):
    tarjeta.cupo_utilizado_inicial = 759_209
    db.session.commit()
    client.post("/movimientos/nuevo", data=gasto(base, tarjeta, fecha="2026-10-17", monto="50.000"))
    html = _pagar(client, base, tarjeta, "50.000")
    assert "$50.000 pasaron de «por pagar con tarjeta» a gastado" in html and "sí baja" not in html


def test_regularizar_cuotas_pagadas_antes_no_toca_cuentas_ni_disponible(client, base):
    from datetime import date
    from app.models import CompraTarjeta, EstadoCuentaTarjeta, Movimiento, TarjetaCredito
    from app.services import saldos, tarjetas
    t = TarjetaCredito(nombre="Visa", cupo_total=1_000_000)
    db.session.add(t)
    db.session.flush()
    db.session.add(EstadoCuentaTarjeta(tarjeta_id=t.id, fecha_inicio=date(2026, 9, 24), fecha_cierre=date(2026, 10, 27),
                                       fecha_vencimiento=date(2026, 11, 11)))
    db.session.commit()
    cat = base["supermercado"]
    tarjetas.registrar_compra(t, date(2026, 6, 1), "Celular", cat, 300_000, 3, 100_000, False)
    antes_saldos = dict(saldos.saldos_de_cuentas())
    antes = tarjetas.tarjetas_del_mes("2026-10", date(2026, 10, 17))
    # las 3 cuotas (se facturan en jun, jul y ago) figuran sin pagar hasta el corte previo al primer periodo real
    pendiente = tarjetas.pendiente_a_regularizar(t, date(2026, 9, 23), date(2026, 10, 17))
    assert pendiente == 300_000
    r = client.post(f"/tarjetas/{t.id}/regularizar", data={"corte": "2026-09-23"})          # solo revisa
    assert Movimiento.query.filter_by(tipo="pago_tarjeta").count() == 0
    client.post(f"/tarjetas/{t.id}/regularizar", data={"corte": "2026-09-23", "confirmar": "1"})
    pago = Movimiento.query.filter_by(tipo="pago_tarjeta").one()
    assert (pago.monto, pago.cuenta_id, pago.fecha) == (300_000, None, date(2026, 9, 23))
    assert saldos.saldos_de_cuentas() == antes_saldos
    assert tarjetas.tarjetas_del_mes("2026-10", date(2026, 10, 17)) == antes
    assert tarjetas.pendiente_a_regularizar(t, date(2026, 9, 23), date(2026, 10, 17)) == 0
    assert tarjetas.resumen_tarjeta(t, date(2026, 10, 17)).por_pagar_cerrados == 0   # los estados cerrados ya no figuran por pagar
    assert client.get("/tarjetas/").status_code == 200
    # una segunda vez no crea otro pago
    client.post(f"/tarjetas/{t.id}/regularizar", data={"corte": "2026-09-23", "confirmar": "1"})
    assert Movimiento.query.filter_by(tipo="pago_tarjeta").count() == 1


def test_regularizar_rechaza_fecha_de_hoy_o_futura(client, base):
    from app.models import Movimiento, TarjetaCredito
    t = TarjetaCredito(nombre="Visa", cupo_total=1)
    db.session.add(t)
    db.session.commit()
    client.post(f"/tarjetas/{t.id}/regularizar", data={"corte": "2026-10-17", "confirmar": "1"})
    assert Movimiento.query.count() == 0
