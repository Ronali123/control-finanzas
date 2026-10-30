"""Dashboard: saldo en banco y gasto por categoría principal."""
from datetime import date

from app.db import db
from app.models import Categoria, Movimiento, PresupuestoMensual
from app.services import presupuesto


def _gasto(cuenta, categoria, monto, fecha=date(2026, 10, 10)):
    db.session.add(Movimiento(tipo="gasto", fecha=fecha, monto=monto, descripcion="x", categoria_id=categoria.id, cuenta_id=cuenta.id))


def test_las_subcategorias_se_suman_en_su_categoria_principal(client, base):
    alimentacion = Categoria(nombre="Alimentación", tipo="gasto", icono="🛒")
    db.session.add(alimentacion)
    db.session.flush()
    carnes = Categoria(nombre="Carnes", tipo="gasto", padre_id=alimentacion.id)
    huevos = Categoria(nombre="Huevos", tipo="gasto", padre_id=alimentacion.id)
    db.session.add_all([carnes, huevos])
    db.session.flush()
    _gasto(base["principal"], carnes, 30_000)
    _gasto(base["principal"], huevos, 5_000)
    _gasto(base["principal"], base["supermercado"], 20_000)
    db.session.add_all([PresupuestoMensual(mes="2026-10", categoria_id=carnes.id, monto=50_000),
                        PresupuestoMensual(mes="2026-10", categoria_id=huevos.id, monto=10_000)])
    db.session.commit()
    filas = presupuesto.por_categoria_principal("2026-10", date(2026, 10, 17))
    ali = next(f for f in filas if f.categoria.nombre == "Alimentación")
    assert ali.gastado == 35_000 and ali.presupuesto == 60_000 and ali.pct == 58 and ali.color == "verde"
    assert [s.categoria.nombre for s in ali.subcategorias] == ["Carnes", "Huevos"]
    assert next(f for f in filas if f.categoria.id == base["supermercado"].id).gastado == 20_000   # sin padre: es su propia principal


def test_otro_mes_no_mezcla_gastos(client, base):
    _gasto(base["principal"], base["supermercado"], 20_000, date(2026, 9, 10))
    db.session.commit()
    assert presupuesto.por_categoria_principal("2026-10", date(2026, 10, 17)) == []
    assert presupuesto.por_categoria_principal("2026-09", date(2026, 10, 17))[0].gastado == 20_000


def test_el_dashboard_muestra_saldo_en_banco_y_las_categorias_principales(client, base):
    _gasto(base["principal"], base["supermercado"], 20_000)
    db.session.commit()
    html = client.get("/").get_data(as_text=True)
    assert "Saldo en banco" in html and "Disponible por día" not in html
    assert "por categoría principal" in html and "grafico-principales" in html
    otro = client.get("/?mes=2026-08").get_data(as_text=True)
    assert "solo se muestra para el mes en curso" in otro and "Aún no hay gastos ni presupuesto" in otro


def test_el_ingreso_extra_excluye_los_ingresos_programados_y_respeta_el_mes(client, base):
    from app.services import consultas
    cuenta, cat = base["principal"], base["sueldo_cat"]
    db.session.add_all([
        Movimiento(tipo="ingreso", fecha=date(2026, 10, 10), monto=1_800_000, descripcion="Sueldo", categoria_id=cat.id,
                   cuenta_id=cuenta.id, ingreso_programado_id=base["sueldo"].id),
        Movimiento(tipo="ingreso", fecha=date(2026, 10, 12), monto=35_000, descripcion="Transferencia", categoria_id=cat.id, cuenta_id=cuenta.id),
        Movimiento(tipo="ingreso", fecha=date(2026, 9, 12), monto=99_000, descripcion="De septiembre", categoria_id=cat.id, cuenta_id=cuenta.id),
        Movimiento(tipo="ingreso", fecha=date(2026, 10, 25), monto=7_000, descripcion="Futuro", categoria_id=cat.id, cuenta_id=cuenta.id),
    ])
    db.session.commit()
    extras = consultas.ingresos_extra("2026-10", date(2026, 10, 17))
    assert [m.monto for m in extras] == [35_000]
    html = client.get("/").get_data(as_text=True)
    assert "Ingreso extra" in html and "$35.000" in html


def test_lo_enviado_a_otras_cuentas_baja_el_disponible_pero_no_el_ahorro_del_mes(client, base):
    from app.services import ahorro, consultas
    hoy = date(2026, 10, 17)
    principal, ahorro_cta = base["principal"], base["ahorro"]
    antes = consultas.resumen_mes(hoy, "2026-10")["resultado"].disponible_real
    ahorro.guardar("2026-10", 300_000, date(2026, 10, 15), principal, ahorro_cta)                 # ahorro del mes: ya se descuenta como planificado
    db.session.add(Movimiento(tipo="transferencia", fecha=date(2026, 10, 16), monto=250_000, descripcion="a otra cuenta",
                              cuenta_id=principal.id, cuenta_destino_id=ahorro_cta.id))
    db.session.commit()
    assert consultas.enviado_a_otras_cuentas("2026-10", hoy) == 250_000                   # no cuenta los 300.000 del ahorro del mes
    db.session.add(Movimiento(tipo="transferencia", fecha=date(2026, 10, 17), monto=50_000, descripcion="vuelve",
                              cuenta_id=ahorro_cta.id, cuenta_destino_id=principal.id))
    db.session.commit()
    assert consultas.enviado_a_otras_cuentas("2026-10", hoy) == 200_000                   # lo que vuelve a la principal se suma
    despues = consultas.resumen_mes(hoy, "2026-10")["resultado"].disponible_real
    assert antes - despues == 300_000 + 200_000


def test_lo_que_pasa_solo_entre_cuentas_de_ahorro_o_hacia_afuera_no_toca_el_disponible(client, base):
    from app.models import Cuenta
    from app.services import consultas
    hoy = date(2026, 10, 17)
    otra = Cuenta(nombre="Otra ahorro", tipo="ahorro", saldo_inicial=0)
    db.session.add(otra)
    db.session.commit()
    antes = consultas.resumen_mes(hoy, "2026-10")["resultado"].disponible_real
    db.session.add_all([
        Movimiento(tipo="transferencia", fecha=hoy, monto=100_000, descripcion="entre ahorros", cuenta_id=base["ahorro"].id, cuenta_destino_id=otra.id),
        Movimiento(tipo="retiro", fecha=hoy, monto=40_000, descripcion="sale al exterior", cuenta_id=base["ahorro"].id),
        Movimiento(tipo="deposito", fecha=hoy, monto=60_000, descripcion="ingreso directo", cuenta_id=otra.id),
    ])
    db.session.commit()
    assert consultas.resumen_mes(hoy, "2026-10")["resultado"].disponible_real == antes
    assert "Ingreso directo a esta cuenta" in client.get("/ahorro/?accion=recibir").get_data(as_text=True)
    assert 'value="recibir" selected' in client.get("/ahorro/?accion=recibir").get_data(as_text=True)
