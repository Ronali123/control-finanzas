"""«Mes que afecta»: cada movimiento tiene su fecha real y el mes al que pertenece (p. ej. el sueldo del 25/10 que paga noviembre)."""
from datetime import date

from app.db import db
from app.models import GastoProgramado, InstanciaGastoProgramado, Movimiento
from app.services import consultas, fechas, programados
from app.services import validacion as v

HOY = date(2026, 10, 26)


def mov(base, tipo, monto, fecha, mes=None, **extra):
    categoria = base["sueldo_cat"] if tipo == "ingreso" else base["supermercado"]
    m = Movimiento(tipo=tipo, monto=monto, fecha=fecha, mes=mes, descripcion="x", categoria_id=categoria.id,
                   cuenta_id=base["principal"].id, **extra)
    db.session.add(m)
    db.session.commit()
    return m


def test_sin_indicar_mes_el_movimiento_pertenece_al_mes_de_su_fecha(base):
    assert mov(base, "gasto", 1000, date(2026, 10, 3)).mes == "2026-10"


def test_el_mes_sugerido_de_un_sueldo_desde_el_20_es_el_siguiente():
    assert fechas.mes_sugerido_ingreso(date(2026, 10, 25)) == "2026-11"
    assert fechas.mes_sugerido_ingreso(date(2026, 12, 30)) == "2027-01"
    assert fechas.mes_sugerido_ingreso(date(2026, 10, 5)) == "2026-10"


def test_validar_mes():
    assert v.mes("", "2026-10") == "2026-10"
    assert v.mes("2026-11", "2026-10") == "2026-11"
    try:
        v.mes("noviembre", "2026-10")
        assert False
    except v.ErrorValidacion:
        pass


def test_un_sueldo_de_octubre_asignado_a_noviembre_cuenta_en_noviembre(base):
    mov(base, "ingreso", 1_600_000, date(2026, 10, 25), mes="2026-11")
    assert consultas.resumen_mes(HOY, "2026-10")["entrada"].ingresos_recibidos == 0
    assert consultas.resumen_mes(HOY, "2026-11")["entrada"].ingresos_recibidos == 1_600_000


def test_un_gasto_pagado_en_octubre_para_noviembre_baja_el_disponible_de_noviembre(base):
    mov(base, "ingreso", 1_600_000, date(2026, 10, 25), mes="2026-11")
    mov(base, "gasto", 400_000, date(2026, 10, 26), mes="2026-11")
    nov = consultas.resumen_mes(HOY, "2026-11")["entrada"]
    octubre = consultas.resumen_mes(HOY, "2026-10")["entrada"]
    assert nov.gastado_hasta_hoy == 400_000 and octubre.gastado_hasta_hoy == 0


def test_el_mes_activo_pasa_a_noviembre_al_recibir_un_ingreso_para_noviembre(base):
    assert consultas.mes_activo(HOY) == "2026-10"
    mov(base, "ingreso", 1_600_000, date(2026, 10, 25), mes="2026-11")
    assert consultas.mes_activo(HOY) == "2026-11"


def test_el_ingreso_recurrente_esperado_se_busca_por_mes_que_afecta(base):
    mov(base, "ingreso", 1_800_000, date(2026, 10, 25), mes="2026-11", ingreso_programado_id=base["sueldo"].id)
    assert [ip.id for ip in consultas.resumen_mes(HOY, "2026-10")["ingresos_por_recibir"]] == [base["sueldo"].id]
    assert consultas.resumen_mes(HOY, "2026-11")["ingresos_por_recibir"] == []


def test_pagar_un_gasto_programado_lo_deja_en_el_mes_de_la_instancia(base):
    gp = GastoProgramado(nombre="Hipoteca", categoria_id=base["internet"].id, monto=500_000, dia_vencimiento=15)
    db.session.add(gp)
    db.session.commit()
    programados.generar_instancias("2026-11")
    inst = InstanciaGastoProgramado.query.filter_by(mes="2026-11").one()
    m = programados.pagar_instancia(inst, 500_000, date(2026, 10, 26), base["principal"].id)
    assert m.mes == "2026-11"
    assert consultas.resumen_mes(HOY, "2026-11")["entrada"].gastado_hasta_hoy == 500_000


def test_se_generan_instancias_solo_para_el_mes_activo_y_el_siguiente():
    assert programados.mes_generable("2026-11", HOY, "2026-11")
    assert programados.mes_generable("2026-12", HOY, "2026-11")
    assert programados.mes_generable("2026-10", HOY, "2026-11")       # el mes en curso (calendario)
    assert not programados.mes_generable("2027-02", HOY, "2026-11")
    assert not programados.mes_generable("2026-08", HOY, "2026-11")


# --- pantallas ----------------------------------------------------------------------------------

def test_formulario_guarda_mes_y_la_lista_muestra_todo_lo_del_mes(client, base, app):
    r = client.post("/movimientos/nuevo", data={
        "tipo": "ingreso", "fecha": "2026-10-25", "mes": "2026-11", "monto": "1.600.000",
        "categoria_id": base["sueldo_cat"].id, "cuenta_id": base["principal"].id, "descripcion": "Sueldo Andrea"})
    assert r.status_code == 302
    assert Movimiento.query.one().mes == "2026-11"
    nov = client.get("/movimientos/?mes=2026-11").get_data(as_text=True)
    octubre = client.get("/movimientos/?mes=2026-10").get_data(as_text=True)
    assert "Sueldo Andrea" in nov and "cuenta para" in nov
    assert "Sueldo Andrea" not in octubre


def test_una_transferencia_tambien_lleva_mes(client, base, app):
    client.post("/movimientos/nuevo", data={
        "tipo": "transferencia", "fecha": "2026-10-25", "mes": "2026-11", "monto": "300.000",
        "cuenta_id": base["principal"].id, "cuenta_destino_id": base["ahorro"].id})
    assert Movimiento.query.one().mes == "2026-11"
    assert "Transferencia" in client.get("/movimientos/?mes=2026-11").get_data(as_text=True)


def test_marcar_recibido_con_mes_que_afecta(client, base, app):
    client.post(f"/movimientos/ingreso-programado/{base['sueldo'].id}/recibir",
                data={"monto": "1.600.000", "fecha": "2026-10-25", "mes": "2026-11", "cuenta_id": base["principal"].id})
    m = Movimiento.query.one()
    assert (m.fecha, m.mes) == (date(2026, 10, 25), "2026-11")


def test_el_dashboard_navega_por_mes_y_responde(client, base, app):
    mov(base, "ingreso", 1_600_000, date(2026, 10, 25), mes="2026-11")
    assert client.get("/").status_code == 200
    html = client.get("/?mes=2026-11").get_data(as_text=True)   # hoy (17/10) el mes activo sigue siendo octubre
    assert "Volver a" in html and "un mes futuro" in html
    assert client.get("/?mes=basura").status_code == 200
    assert client.get("/programados/?mes=2026-12").status_code == 200


# --- ahorro del mes: guardar o no ahorrar -------------------------------------------------------

def _ahorro(app, base, monto=300_000):
    from app.services import ajustes
    from app.models import Cuenta
    ajustes.guardar(ajustes.AHORRO_MENSUAL, monto)
    db.session.commit()
    return Cuenta.query.filter_by(tipo="ahorro").one()


def test_guardar_el_ahorro_envia_la_plata_y_resta_el_monto_real(base, app):
    from app.services import ahorro
    from app.services.saldos import saldos_de_cuentas
    destino = _ahorro(app, base)
    assert consultas.resumen_mes(HOY, "2026-11")["entrada"].ahorro_planificado == 300_000
    ahorro.guardar("2026-11", 350_000, date(2026, 10, 26), base["principal"], destino)
    assert consultas.resumen_mes(HOY, "2026-11")["entrada"].ahorro_planificado == 350_000   # el monto real, no el planificado
    mov = Movimiento.query.one()
    assert (mov.tipo, mov.mes) == ("transferencia", "2026-11")
    s = saldos_de_cuentas()
    assert s[destino.id] == 1_350_000 and s[base["principal"].id] == 500_000 - 350_000


def test_no_ahorrar_este_mes_devuelve_todo_al_disponible_y_se_puede_deshacer(base, app):
    from app.services import ahorro
    _ahorro(app, base)
    antes = consultas.resumen_mes(HOY, "2026-11")["resultado"].disponible_real
    ahorro.omitir("2026-11")
    assert consultas.resumen_mes(HOY, "2026-11")["resultado"].disponible_real == antes + 300_000
    assert Movimiento.query.count() == 0
    ahorro.deshacer(ahorro.del_mes("2026-11"))
    assert consultas.resumen_mes(HOY, "2026-11")["resultado"].disponible_real == antes


def test_deshacer_el_ahorro_guardado_borra_la_transferencia(base, app):
    from app.services import ahorro
    destino = _ahorro(app, base)
    ahorro.guardar("2026-11", 300_000, date(2026, 10, 26), base["principal"], destino)
    ahorro.deshacer(ahorro.del_mes("2026-11"))
    assert Movimiento.query.count() == 0 and ahorro.del_mes("2026-11") is None


def test_ahorro_desde_el_dashboard(client, base, app):
    from app.models import AhorroGuardado, Cuenta
    destino = _ahorro(app, base)
    r = client.post("/ahorro/guardar", data={"monto": "300.000", "cuenta_destino_id": destino.id,
                                             "fecha": "2026-10-17", "mes": "2026-11"})
    assert r.status_code == 302 and AhorroGuardado.query.one().estado == "guardado"
    assert "Ahorro guardado" in client.get("/?mes=2026-11").get_data(as_text=True)
    client.post("/ahorro/2026-11/deshacer")
    client.post("/ahorro/2026-11/omitir")
    assert AhorroGuardado.query.one().estado == "omitido"
    assert "Sin ahorro este mes" in client.get("/?mes=2026-11").get_data(as_text=True)


def test_borrar_la_transferencia_del_ahorro_lo_deshace(client, base, app):
    from app.services import ahorro
    destino = _ahorro(app, base)
    ahorro.guardar("2026-11", 300_000, date(2026, 10, 17), base["principal"], destino)
    client.post(f"/movimientos/{Movimiento.query.one().id}/eliminar")
    assert ahorro.del_mes("2026-11") is None and Movimiento.query.count() == 0


def test_las_flechas_de_mes_funcionan_en_movimientos_presupuesto_y_programados(client, base):
    for url in ("/movimientos/?mes=2026-10", "/presupuesto/?mes=2026-10", "/programados/?mes=2026-10"):
        html = client.get(url).get_data(as_text=True)
        assert "mes=2026-09" in html and "mes=2026-11" in html
    assert "mes=2026-12" in client.get("/movimientos/?mes=2026-11&tipo=gasto").get_data(as_text=True)
