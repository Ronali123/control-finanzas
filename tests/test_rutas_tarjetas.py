"""Pantalla de tarjetas, formularios con «Pagar con» y migración de bases antiguas."""
from datetime import date

import pytest
from sqlalchemy import create_engine, inspect, text

from app.db import db
from app.migraciones import COLUMNAS_NUEVAS, migrar
from app.models import CompraTarjeta, Movimiento, TarjetaCredito
from app.services import tarjetas


@pytest.fixture
def tarjeta(base):
    """Tarjeta que cierra el día 20."""
    t = TarjetaCredito(nombre="Mastercard", banco="Itaú", cupo_total=1_500_000, dia_cierre=20)
    db.session.add(t)
    db.session.commit()
    return t


def gasto(base, tarjeta, **cambios):
    datos = {"tipo": "gasto", "fecha": "2026-10-10", "monto": "90.000", "categoria_id": base["supermercado"].id,
             "medio": "tarjeta", "tarjeta_id": tarjeta.id, "forma": "contado", "descripcion": "Compra"}
    datos.update(cambios)
    return datos


# --- páginas ----------------------------------------------------------------------------------

def test_la_pantalla_de_tarjetas_responde_con_y_sin_datos(client, base):
    assert client.get("/tarjetas/").status_code == 200


def test_la_pantalla_es_corta_y_muestra_el_contado_del_ciclo(client, base, tarjeta):
    client.post("/movimientos/nuevo", data=gasto(base, tarjeta, monto="90.000", fecha="2026-10-10", descripcion="Super"))
    client.post("/movimientos/nuevo", data=gasto(base, tarjeta, monto="120.000", forma="cuotas", cuotas="3", valor_cuota="40.000",
                                                 descripcion="TV"))
    html = client.get("/tarjetas/").get_data(as_text=True)
    assert "Compras al contado desde el" in html and "Super" in html and "Por pagar antes del cierre" in html
    assert "Compras en cuotas" in html and "3 × $40.000" in html            # las cuotas van aparte, solo informativas
    assert "Total al contado" in html and "$90.000" in html and "$120.000" not in html
    for texto in ("Cómo usar esta pantalla", "Periodos", "Rotativo", "CAE", "Regularizar", "avance"):
        assert texto not in html


def test_cada_tarjeta_tiene_su_pestana(client, base, tarjeta):
    otra = TarjetaCredito(nombre="Visa", cupo_total=500_000, dia_cierre=5)
    db.session.add(otra)
    db.session.commit()
    html = client.get("/tarjetas/").get_data(as_text=True)
    assert "Mastercard" in html and "Visa" in html and "Cierra el día 20" in html
    assert "Cierra el día 5" in client.get(f"/tarjetas/?t={otra.id}").get_data(as_text=True)


def test_editar_el_cupo_desde_la_pagina(client, base, tarjeta):
    client.post(f"/tarjetas/{tarjeta.id}/cupo", data={"cupo_total": "3.000.000", "cupo_utilizado": "759.209"})
    cupo = tarjetas.resumen_cupo(tarjeta)
    assert (cupo["total"], cupo["utilizado_estimado"]) == (3_000_000, 759_209)
    html = client.get("/tarjetas/").get_data(as_text=True)
    assert "759.209" in html and "2.240.791" in html                          # utilizado y disponible
    r = client.post(f"/tarjetas/{tarjeta.id}/cupo", data={"cupo_total": "abc", "cupo_utilizado": "1"}, follow_redirects=True)
    assert "Cupo total" in r.get_data(as_text=True) and tarjetas.resumen_cupo(tarjeta)["total"] == 3_000_000


def test_el_pago_se_registra_como_pago_de_tarjeta_y_baja_lo_por_pagar(client, base, tarjeta):
    client.post("/movimientos/nuevo", data=gasto(base, tarjeta, monto="90.000", fecha="2026-10-10"))
    client.post(f"/tarjetas/{tarjeta.id}/pagar", data={"monto": "90.000", "cuenta_id": base["principal"].id, "fecha": "2026-10-17"})
    assert Movimiento.query.filter_by(tipo="pago_tarjeta").one().etiqueta_tipo == "Pago de tarjeta"
    assert tarjetas.resumen_tarjeta(tarjeta, date(2026, 10, 17)).por_pagar == 0


def test_la_configuracion_pide_solo_nombre_banco_y_dia_de_cierre(client, base):
    html = client.get("/configuracion/tarjetas?nueva=1").get_data(as_text=True)
    assert "Día de cierre" in html and "Cupo" not in html and "Rotativo" not in html and "CAE" not in html
    client.post("/configuracion/tarjetas/guardar", data={"nombre": "Visa", "banco": "BCI", "dia_cierre": "27"})
    t = TarjetaCredito.query.one()
    assert (t.dia_cierre, t.cupo_total) == (27, 0)


def test_el_dashboard_muestra_el_bloque_de_pagar_antes_del_cierre(client, base, tarjeta):
    html = client.get("/").get_data(as_text=True)
    assert "Pagar la tarjeta antes del cierre" in html and "Mastercard" in html


def test_el_dashboard_avisa_cuando_el_cierre_esta_cerca(client, base, tarjeta):
    client.post("/movimientos/nuevo", data=gasto(base, tarjeta, monto="90.000", fecha="2026-10-10"))   # cierra el 20/10; hoy es 17/10
    html = client.get("/").get_data(as_text=True)
    assert "Paga $90.000 antes del 20/10/2026" in html and "en 3 días" in html


# --- registrar compras desde el formulario de gasto ---------------------------------------------

def test_compra_al_contado_con_tarjeta_desde_el_formulario(client, base, tarjeta):
    r = client.post("/movimientos/nuevo", data=gasto(base, tarjeta), follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "Compra con tarjeta registrada" in html and "cierre del 20/10/2026" in html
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

def test_pagar_la_tarjeta_desde_la_cuenta_principal(client, base, tarjeta):
    r = client.post(f"/tarjetas/{tarjeta.id}/pagar", data={"monto": "200.000", "cuenta_id": base["principal"].id,
                                                          "fecha": "2026-10-04"}, follow_redirects=True)
    assert "Pago de $200.000 registrado" in r.get_data(as_text=True)
    pago = Movimiento.query.filter_by(tipo="pago_tarjeta").one()
    assert (pago.monto, pago.cuenta_id, pago.estado_cuenta_id) == (200_000, base["principal"].id, None)


@pytest.mark.parametrize("datos, mensaje", [
    ({"monto": "0"}, "mayor a 0"),
    ({"monto": "5.000", "fecha": "2026-12-01"}, "no puede ser futura"),
    ({"monto": "5.000", "cuenta_id": "999"}, "elige una cuenta"),
])
def test_pago_de_tarjeta_invalido_no_se_guarda(client, base, tarjeta, datos, mensaje):
    form = {"monto": "5.000", "cuenta_id": base["principal"].id, "fecha": "2026-10-10"}
    form.update(datos)
    r = client.post(f"/tarjetas/{tarjeta.id}/pagar", data=form, follow_redirects=True)
    assert mensaje in r.get_data(as_text=True)
    assert Movimiento.query.filter_by(tipo="pago_tarjeta").count() == 0


def test_eliminar_una_compra_desde_tarjetas(client, base, tarjeta):
    client.post("/movimientos/nuevo", data=gasto(base, tarjeta))
    compra = CompraTarjeta.query.one()
    client.post(f"/tarjetas/compra/{compra.id}/eliminar")
    assert CompraTarjeta.query.count() == 0 and Movimiento.query.count() == 0


def test_la_tarjeta_exige_dia_de_cierre(client, base):
    r = client.post("/configuracion/tarjetas/guardar", data={"nombre": "Visa", "cupo_total": "1.000.000", "dia_cierre": ""},
                    follow_redirects=True)
    assert TarjetaCredito.query.count() == 0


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
    client.post("/movimientos/nuevo", data=gasto(base, tarjeta, fecha="2026-09-25", monto="90.000"))
    html = _pagar(client, base, tarjeta, "90.000")
    assert "$90.000 cubrieron compras de meses anteriores" in html and "tu disponible no cambia" in html


def test_el_aviso_dice_cuando_el_pago_si_baja_el_disponible(client, base, tarjeta):
    tarjeta.cupo_utilizado_inicial = 180_000
    db.session.commit()
    html = _pagar(client, base, tarjeta, "100.000")
    assert "$100.000 corresponden a deuda anterior a la app" in html and "sí baja tu disponible" in html


def test_un_pago_mixto_se_reparte_en_el_aviso(client, base, tarjeta):
    client.post("/movimientos/nuevo", data=gasto(base, tarjeta, fecha="2026-09-25", monto="40.000"))     # septiembre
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


