"""Generación mensual de gastos programados y ciclo de vida de los créditos."""
from datetime import date

from app.db import db
from app.models import Credito, GastoProgramado, InstanciaGastoProgramado, Movimiento
from app.services import ajustes, programados


def crear_fijo(base, monto=24_990, nombre="Internet"):
    gp = GastoProgramado(nombre=nombre, categoria_id=base["internet"].id, tipo="fijo", monto=monto,
                         dia_vencimiento=31, cuenta_id=base["principal"].id)
    db.session.add(gp)
    db.session.commit()
    return gp


def crear_credito(base, cuotas_total=3, pagadas=0, moneda="CLP", cuota=185_000):
    credito = Credito(nombre="Consumo", tipo="consumo", moneda=moneda, cuota=cuota, dia_vencimiento=10,
                      cuotas_total=cuotas_total, cuotas_pagadas=pagadas, saldo=1_000_000, cuenta_id=base["principal"].id)
    db.session.add(credito)
    db.session.flush()
    programados.sincronizar_gasto_de_credito(credito)
    db.session.commit()
    return credito


def test_generar_instancias_crea_una_pendiente_por_gasto_y_no_duplica(base):
    crear_fijo(base)
    assert programados.generar_instancias("2026-10") == 1
    assert programados.generar_instancias("2026-10") == 0
    inst = InstanciaGastoProgramado.query.one()
    assert (inst.estado, inst.monto_estimado, inst.mes) == ("pendiente", 24_990, "2026-10")


def test_cada_mes_tiene_su_propia_instancia(base):
    crear_fijo(base)
    programados.generar_instancias("2026-10")
    programados.generar_instancias("2026-11")
    assert InstanciaGastoProgramado.query.count() == 2


def test_dia_de_vencimiento_31_se_recorta_en_meses_cortos(base):
    crear_fijo(base)
    programados.generar_instancias("2026-11")
    assert InstanciaGastoProgramado.query.one().fecha_vencimiento == date(2026, 11, 30)


def test_gasto_inactivo_no_genera_instancias(base):
    gp = crear_fijo(base)
    gp.activo = False
    db.session.commit()
    programados.generar_instancias("2026-10")
    assert InstanciaGastoProgramado.query.count() == 0


def test_pagar_crea_el_gasto_con_la_categoria_y_cuenta(base):
    crear_fijo(base)
    programados.generar_instancias("2026-10")
    inst = InstanciaGastoProgramado.query.one()
    mov = programados.pagar_instancia(inst, 25_500, date(2026, 10, 9), base["principal"].id)
    assert (mov.tipo, mov.monto, mov.categoria_id, mov.cuenta_id) == ("gasto", 25_500, base["internet"].id, base["principal"].id)
    assert inst.estado == "pagado" and inst.monto_real == 25_500 and inst.movimiento_id == mov.id


def test_no_se_puede_pagar_dos_veces(base):
    crear_fijo(base)
    programados.generar_instancias("2026-10")
    inst = InstanciaGastoProgramado.query.one()
    programados.pagar_instancia(inst, 24_990, date(2026, 10, 9), base["principal"].id)
    try:
        programados.pagar_instancia(inst, 24_990, date(2026, 10, 9), base["principal"].id)
    except programados.ErrorNegocio:
        pass
    else:
        raise AssertionError("debió rechazar el segundo pago")
    assert Movimiento.query.count() == 1


def test_pagar_una_cuota_de_credito_suma_una_cuota_pagada(base):
    credito = crear_credito(base, cuotas_total=3, pagadas=0)
    programados.generar_instancias("2026-10")
    programados.pagar_instancia(InstanciaGastoProgramado.query.one(), 185_000, date(2026, 10, 10), base["principal"].id)
    assert credito.cuotas_pagadas == 1 and credito.cuotas_restantes == 2


def test_el_ultimo_pago_deja_de_generar_cuotas(base):
    credito = crear_credito(base, cuotas_total=3, pagadas=2)
    programados.generar_instancias("2026-10")
    programados.pagar_instancia(InstanciaGastoProgramado.query.one(), 185_000, date(2026, 10, 10), base["principal"].id)
    assert credito.cuotas_restantes == 0
    assert programados.generar_instancias("2026-11") == 0


def test_credito_ya_pagado_por_completo_no_genera_cuotas(base):
    crear_credito(base, cuotas_total=12, pagadas=12)
    assert programados.generar_instancias("2026-10") == 0


def test_deshacer_el_ultimo_pago_reactiva_el_credito(base):
    credito = crear_credito(base, cuotas_total=3, pagadas=2)
    programados.generar_instancias("2026-10")
    inst = InstanciaGastoProgramado.query.one()
    programados.pagar_instancia(inst, 185_000, date(2026, 10, 10), base["principal"].id)
    programados.deshacer_pago(inst)
    assert credito.cuotas_pagadas == 2
    assert credito.gasto_programado.activo is True
    assert programados.generar_instancias("2026-11") == 1


def test_credito_archivado_no_genera_cuotas(base):
    credito = crear_credito(base)
    credito.activo = False
    programados.sincronizar_gasto_de_credito(credito)
    db.session.commit()
    assert programados.generar_instancias("2026-10") == 0


def test_cuota_en_uf_sin_valor_de_uf_se_estima_en_cero(base):
    crear_credito(base, moneda="UF", cuota=125_000)
    programados.generar_instancias("2026-10")
    assert InstanciaGastoProgramado.query.one().monto_estimado == 0
    ajustes.guardar(ajustes.VALOR_UF, 4_000_000)
    db.session.commit()
    programados.generar_instancias("2026-10")
    assert InstanciaGastoProgramado.query.one().monto_estimado == 500_000
