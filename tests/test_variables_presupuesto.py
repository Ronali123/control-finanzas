"""Gastos variables recurrentes (estimación, pago, historial) y presupuesto mensual por categoría."""
from datetime import date

from app.db import db
from app.models import GastoProgramado, InstanciaGastoProgramado, Movimiento, PresupuestoMensual
from app.services import ajustes, presupuesto, programados
from tests.conftest import HOY


def crear_variable(base, manual=30_000, nombre="Luz"):
    gp = GastoProgramado(nombre=nombre, categoria_id=base["internet"].id, tipo="variable_recurrente", monto=manual,
                         dia_vencimiento=20, cuenta_id=base["principal"].id)
    db.session.add(gp)
    db.session.commit()
    return gp


def pagar_mes(gp, mes, monto):
    programados.generar_instancias(mes)
    inst = InstanciaGastoProgramado.query.filter_by(gasto_programado_id=gp.id, mes=mes).one()
    programados.pagar_instancia(inst, monto, date(int(mes[:4]), int(mes[5:]), 20), gp.cuenta_id)
    return inst


def estimado(gp, mes):
    return InstanciaGastoProgramado.query.filter_by(gasto_programado_id=gp.id, mes=mes).one().monto_estimado


# --- estimación -------------------------------------------------------------------------------

def test_sin_historial_usa_el_monto_manual(base):
    gp = crear_variable(base, manual=30_000)
    programados.generar_instancias("2026-10")
    assert estimado(gp, "2026-10") == 30_000


def test_con_historial_usa_el_promedio_de_los_ultimos_tres_pagados(base):
    gp = crear_variable(base)
    for mes, monto in [("2026-04", 1_000_000), ("2026-05", 40_000), ("2026-06", 50_000), ("2026-07", 60_000)]:
        pagar_mes(gp, mes, monto)
    programados.generar_instancias("2026-10")
    assert estimado(gp, "2026-10") == 50_000   # (40.000 + 50.000 + 60.000) / 3; el de abril queda fuera


def test_la_ventana_se_configura_a_6_o_12(base):
    gp = crear_variable(base)
    for mes, monto in [("2026-01", 10_000), ("2026-02", 20_000), ("2026-03", 30_000), ("2026-04", 40_000)]:
        pagar_mes(gp, mes, monto)
    ajustes.guardar(ajustes.VENTANA_PROMEDIO, 6)
    db.session.commit()
    programados.generar_instancias("2026-10")
    assert estimado(gp, "2026-10") == 25_000
    ajustes.guardar(ajustes.VENTANA_PROMEDIO, 3)
    db.session.commit()
    programados.generar_instancias("2026-10")   # refresca la pendiente
    assert estimado(gp, "2026-10") == 30_000


def test_ventana_invalida_vuelve_a_3(base):
    ajustes.guardar(ajustes.VENTANA_PROMEDIO, 5)
    db.session.commit()
    assert ajustes.ventana_promedio() == 3


def test_solo_cuentan_meses_pagados_y_anteriores(base):
    gp = crear_variable(base)
    pagar_mes(gp, "2026-08", 40_000)
    programados.generar_instancias("2026-09")      # septiembre queda pendiente: no entra al promedio
    programados.generar_instancias("2026-10")
    assert estimado(gp, "2026-10") == 40_000


def test_pagar_un_mes_actualiza_la_estimacion_del_siguiente_pendiente(base):
    gp = crear_variable(base)
    programados.generar_instancias("2026-10")
    pagar_mes(gp, "2026-09", 70_000)
    programados.generar_instancias("2026-10")
    assert estimado(gp, "2026-10") == 70_000


def test_al_pagar_se_muestra_la_diferencia_contra_lo_estimado(base):
    gp = crear_variable(base, manual=30_000)
    inst = pagar_mes(gp, "2026-10", 38_000)
    assert (inst.monto_estimado, inst.monto_real, inst.diferencia) == (30_000, 38_000, 8_000)
    assert Movimiento.query.one().monto == 38_000


def test_el_estimado_de_variable_cuenta_como_comprometido(base):
    gp = crear_variable(base, manual=45_000)
    from app.services import consultas
    programados.generar_instancias("2026-10")
    assert consultas.resumen_mes(HOY)["entrada"].comprometido_pendiente == 45_000


def test_los_fijos_no_cambian(base):
    gp = GastoProgramado(nombre="Internet", categoria_id=base["internet"].id, tipo="fijo", monto=24_990, dia_vencimiento=5)
    db.session.add(gp)
    db.session.commit()
    pagar_mes(gp, "2026-09", 99_999)
    programados.generar_instancias("2026-10")
    assert estimado(gp, "2026-10") == 24_990


# --- rutas de variables -----------------------------------------------------------------------

def test_crear_variable_desde_el_formulario_y_ver_historial(client, base):
    r = client.post("/programados/nuevo", data={
        "nombre": "Agua", "categoria_id": base["internet"].id, "monto": "20.000", "dia_vencimiento": "15",
        "tipo": "variable_recurrente", "cuenta_id": base["principal"].id}, follow_redirects=True)
    assert r.status_code == 200
    gp = GastoProgramado.query.one()
    assert gp.tipo == "variable_recurrente"
    pagar_mes(gp, "2026-09", 25_000)
    r = client.get(f"/programados/{gp.id}/historial")
    assert r.status_code == 200
    assert "Agua" in r.text and "$25.000" in r.text


def test_tipo_invalido_se_rechaza(client, base):
    client.post("/programados/nuevo", data={"nombre": "X", "categoria_id": base["internet"].id, "monto": "1000",
                                            "dia_vencimiento": "1", "tipo": "otro"})
    assert GastoProgramado.query.count() == 0


def test_cambiar_la_ventana_desde_parametros(client, base):
    r = client.post("/configuracion/parametros/guardar", data={"ahorro_mensual": "0", "ventana_promedio": "12", "valor_uf": ""},
                    follow_redirects=True)
    assert r.status_code == 200
    assert ajustes.ventana_promedio() == 12


# --- presupuesto ------------------------------------------------------------------------------

def gasto(base, cat, monto, dia=10, mes=(2026, 10)):
    db.session.add(Movimiento(fecha=date(*mes, dia), monto=monto, descripcion="g", tipo="gasto",
                              categoria_id=base[cat].id, cuenta_id=base["principal"].id))
    db.session.commit()


def test_fijar_y_quitar_presupuesto(base):
    presupuesto.fijar("2026-10", base["supermercado"].id, 300_000)
    db.session.commit()
    assert presupuesto.presupuestos_del_mes("2026-10") == {base["supermercado"].id: 300_000}
    presupuesto.fijar("2026-10", base["supermercado"].id, 0)
    db.session.commit()
    assert PresupuestoMensual.query.count() == 0


def test_filas_muestran_gastado_porcentaje_y_color(base):
    presupuesto.fijar("2026-10", base["supermercado"].id, 100_000)
    presupuesto.fijar("2026-10", base["internet"].id, 100_000)
    db.session.commit()
    gasto(base, "supermercado", 95_000)
    gasto(base, "internet", 40_000)
    filas = {f.categoria.nombre: f for f in presupuesto.filas_del_mes("2026-10", HOY)}
    assert (filas["Supermercado"].pct, filas["Supermercado"].color, filas["Supermercado"].restante) == (95, "rojo", 5_000)
    assert (filas["Internet"].pct, filas["Internet"].color) == (40, "verde")


def test_gastos_futuros_no_cuentan_hasta_hoy(base):
    presupuesto.fijar("2026-10", base["supermercado"].id, 100_000)
    db.session.commit()
    gasto(base, "supermercado", 30_000, dia=10)
    assert presupuesto.filas_del_mes("2026-10", HOY)[0].gastado == 30_000


def test_copiar_mes_anterior_no_pisa_lo_existente(base):
    presupuesto.fijar("2026-09", base["supermercado"].id, 300_000)
    presupuesto.fijar("2026-09", base["internet"].id, 25_000)
    presupuesto.fijar("2026-10", base["internet"].id, 30_000)
    db.session.commit()
    assert presupuesto.copiar_mes_anterior("2026-10") == 1
    assert presupuesto.presupuestos_del_mes("2026-10") == {base["supermercado"].id: 300_000, base["internet"].id: 30_000}


def test_copiar_mes_anterior_cruza_el_cambio_de_año(base):
    presupuesto.fijar("2026-12", base["supermercado"].id, 1)
    db.session.commit()
    assert presupuesto.copiar_mes_anterior("2027-01") == 1


def test_semaforo_sin_presupuesto_es_none(base):
    assert presupuesto.semaforo_del_mes(HOY) is None


def test_semaforo_del_mes_compara_gasto_con_dias(base):
    presupuesto.fijar("2026-10", base["supermercado"].id, 100_000)
    db.session.commit()
    gasto(base, "internet", 900_000)            # sin presupuesto: no entra al semáforo
    gasto(base, "supermercado", 50_000)         # 50 % del presupuesto; hoy es 17/31 = 54 % de los días
    s = presupuesto.semaforo_del_mes(HOY)
    assert (s.pct_gastado, s.pct_dias, s.color) == (50, 54, "verde")
    gasto(base, "supermercado", 10_000)         # 60 % -> +6 puntos
    assert presupuesto.semaforo_del_mes(HOY).color == "amarillo"
    gasto(base, "supermercado", 10_000)         # 70 % -> +16 puntos
    assert presupuesto.semaforo_del_mes(HOY).color == "rojo"


# --- rutas de presupuesto ---------------------------------------------------------------------

def test_pantallas_responden(client, base):
    assert client.get("/presupuesto/").status_code == 200
    assert client.get("/presupuesto/?mes=2026-09").status_code == 200
    assert client.get("/presupuesto/?mes=basura").status_code == 200   # mes inválido: vuelve al actual
    assert client.get("/").status_code == 200


def test_guardar_presupuesto_desde_el_formulario(client, base):
    r = client.post("/presupuesto/guardar", data={
        "mes": "2026-10", f"monto_{base['supermercado'].id}": "300.000", f"monto_{base['internet'].id}": ""},
        follow_redirects=True)
    assert r.status_code == 200
    assert presupuesto.presupuestos_del_mes("2026-10") == {base["supermercado"].id: 300_000}
    assert "Semáforo" in client.get("/").text


def test_guardar_monto_invalido_no_guarda_nada(client, base):
    client.post("/presupuesto/guardar", data={
        "mes": "2026-10", f"monto_{base['supermercado'].id}": "1000", f"monto_{base['internet'].id}": "abc"})
    assert PresupuestoMensual.query.count() == 0


def test_copiar_y_sugeridos_por_ruta(client, base):
    presupuesto.fijar("2026-09", base["supermercado"].id, 200_000)
    base["internet"].presupuesto_sugerido = 25_000
    db.session.commit()
    client.post("/presupuesto/copiar", data={"mes": "2026-10"})
    client.post("/presupuesto/sugeridos", data={"mes": "2026-10"})
    assert presupuesto.presupuestos_del_mes("2026-10") == {base["supermercado"].id: 200_000, base["internet"].id: 25_000}
