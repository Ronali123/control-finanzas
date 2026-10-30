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
