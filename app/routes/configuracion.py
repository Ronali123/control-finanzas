"""Configuración: cuentas, categorías, tarjetas, créditos, ingresos recurrentes y parámetros.

Cada sección es una clase con el mismo contrato (filas, campos, valores, guardar, borrar, reactivar), y
dos rutas genéricas las atienden. Regla común de borrado: si el registro ya tiene historial se ARCHIVA
(deja de aparecer en listas y totales, conserva su historia y se puede reactivar); si no, se elimina.
"""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from ..db import db
from ..models import (
    Categoria, CompraTarjeta, Credito, Cuenta, GastoProgramado, IngresoProgramado,
    InstanciaGastoProgramado, Movimiento,
    MONEDAS_CREDITO, TIPOS_CATEGORIA, TIPOS_CREDITO, TIPOS_CUENTA, TarjetaCredito,
)
from ..reloj import hoy
from ..services import ajustes, fechas, programados, uf, validacion as v
from ..services.formato import clp
from ..services.presupuesto_calculo import VENTANA_POR_DEFECTO, VENTANAS_PROMEDIO
from ..services.saldos import saldos_de_cuentas
from ..services.validacion import ErrorValidacion

bp = Blueprint("configuracion", __name__, url_prefix="/configuracion")

ETIQUETA_TIPO_CUENTA = {"principal": "Principal", "ahorro": "Ahorro", "efectivo": "Efectivo"}


def campo(nombre, etiqueta, tipo="texto", opciones=None, requerido=False, ayuda=""):
    return {"nombre": nombre, "etiqueta": etiqueta, "tipo": tipo, "opciones": opciones or [],
            "requerido": requerido, "ayuda": ayuda}


def _opciones_cuentas():
    activas = Cuenta.query.filter_by(activa=True).all()
    orden = {"principal": 0, "ahorro": 1, "efectivo": 2}
    activas.sort(key=lambda c: (orden.get(c.tipo, 9), c.nombre))
    return [(str(c.id), f"{c.nombre} ({ETIQUETA_TIPO_CUENTA[c.tipo].lower()})") for c in activas]


def _cuenta_o_none(valor, campo_nombre="Cuenta"):
    if not (valor or "").strip():
        return None
    cuenta = db.session.get(Cuenta, int(valor)) if str(valor).isdigit() else None
    if cuenta is None or not cuenta.activa:
        raise ErrorValidacion(f"{campo_nombre}: cuenta inválida.")
    return cuenta


def _tasa(texto, campo_nombre="Tasa mensual"):
    if not (texto or "").strip():
        return None
    try:
        return uf.texto_a_entero(texto.replace("%", ""), 2)
    except ValueError as error:
        raise ErrorValidacion(f"{campo_nombre}: {error}.")


def _dia_opcional(texto, campo_nombre):
    return v.dia_del_mes(texto, campo_nombre) if (texto or "").strip() else None


class Seccion:
    clave = titulo = ayuda = ""
    columnas: list[str] = []
    modelo = None
    solo_formulario = False

    def filas(self) -> list[dict]:
        return []

    def campos(self, obj=None) -> list[dict]:
        return []

    def valores(self, obj) -> dict:
        return {}

    def guardar(self, obj, form) -> str:
        raise NotImplementedError

    def borrar(self, obj) -> str:
        raise ErrorValidacion("Esta sección no permite eliminar.")

    def reactivar(self, obj) -> str:
        raise ErrorValidacion("Esta sección no permite reactivar.")


def _fila(obj_id, celdas, activo=True, reactivable=True, sub_de=None):
    return {"id": obj_id, "celdas": celdas, "activo": activo, "reactivable": reactivable, "sub_de": sub_de}


# --- cuentas ------------------------------------------------------------------------------------

class Cuentas(Seccion):
    clave, titulo = "cuentas", "Cuentas y bancos"
    ayuda = ("Tu cuenta principal recibe los ingresos y paga casi todo; las de ahorro y el efectivo se mueven con "
             "transferencias. Si una cuenta ya tiene movimientos, «eliminar» la archiva (no pierdes el historial).")
    columnas = ["Cuenta", "Banco", "Tipo", "Saldo actual", "Estado"]
    modelo = Cuenta

    def filas(self):
        saldos = saldos_de_cuentas()
        orden = {"principal": 0, "ahorro": 1, "efectivo": 2}
        cuentas = sorted(Cuenta.query.all(), key=lambda c: (not c.activa, orden.get(c.tipo, 9), c.nombre))
        return [_fila(c.id, [c.nombre, c.banco or "", ETIQUETA_TIPO_CUENTA[c.tipo],
                             (clp(saldos[c.id]), "neg" if saldos[c.id] < 0 else "pos"),
                             "Activa" if c.activa else "Archivada"], c.activa) for c in cuentas]

    def campos(self, obj=None):
        return [
            campo("nombre", "Nombre", requerido=True),
            campo("banco", "Banco o institución"),
            campo("tipo", "Tipo", "select", [(t, ETIQUETA_TIPO_CUENTA[t]) for t in TIPOS_CUENTA], True,
                  "Solo puede haber una cuenta principal."),
            campo("saldo_inicial", "Saldo actual" if obj else "Saldo inicial", "monto",
                  ayuda=("Escribe cuánto dinero hay hoy en la cuenta; se ajusta el saldo inicial para que cuadre."
                         if obj else "Lo que tiene la cuenta hoy, al empezar a usarla en la app.")),
        ]

    def valores(self, obj):
        if obj is None:
            return {"tipo": "ahorro", "saldo_inicial": "0"}
        return {"nombre": obj.nombre, "banco": obj.banco or "", "tipo": obj.tipo,
                "saldo_inicial": saldos_de_cuentas().get(obj.id, obj.saldo_inicial)}

    def guardar(self, obj, form):
        nombre = v.requerido(form.get("nombre"), "Nombre", 80)
        banco = v.opcional(form.get("banco"), "Banco", 80)
        tipo = v.una_de(form.get("tipo"), "Tipo", TIPOS_CUENTA)
        saldo_inicial = v.monto(form.get("saldo_inicial") or "0", "Saldo inicial", minimo=0)
        otra = Cuenta.query.filter(Cuenta.tipo == "principal", Cuenta.activa.is_(True),
                                   Cuenta.id != (obj.id if obj else 0)).first()
        aviso = ""
        if tipo == "principal":
            if otra is not None:
                otra.tipo = "ahorro"
                aviso = f" «{otra.nombre}» pasó a cuenta de ahorro (solo hay una principal)."
        elif otra is None:
            raise ErrorValidacion("Debe existir una cuenta principal: marca esta (u otra) como principal.")
        nueva = obj is None
        if nueva:
            obj = Cuenta()
            db.session.add(obj)
        if not nueva:
            # el monto escrito es el saldo ACTUAL: se ajusta el saldo inicial restando lo que ya movieron los movimientos
            movido = saldos_de_cuentas().get(obj.id, obj.saldo_inicial) - obj.saldo_inicial
            saldo_inicial = saldo_inicial - movido
        obj.nombre, obj.banco, obj.tipo, obj.saldo_inicial = nombre, banco, tipo, saldo_inicial
        return ("Cuenta creada." if nueva else "Cuenta actualizada.") + aviso

    def borrar(self, obj):
        if obj.tipo == "principal" and obj.activa:
            raise ErrorValidacion("No puedes eliminar la cuenta principal: marca otra cuenta como principal primero.")
        saldo = saldos_de_cuentas().get(obj.id, 0)
        if saldo != 0:
            raise ErrorValidacion(f"La cuenta tiene un saldo de {clp(saldo)}: transfiérelo a otra cuenta antes de eliminarla.")
        en_uso = (
            Movimiento.query.filter((Movimiento.cuenta_id == obj.id) | (Movimiento.cuenta_destino_id == obj.id)).first()
            or GastoProgramado.query.filter_by(cuenta_id=obj.id).first()
            or IngresoProgramado.query.filter_by(cuenta_id=obj.id).first()
            or Credito.query.filter_by(cuenta_id=obj.id).first()
        )
        if en_uso:
            obj.activa = False
            return "Cuenta archivada: conserva su historial pero ya no aparece en listas ni totales."
        db.session.delete(obj)
        return "Cuenta eliminada."

    def reactivar(self, obj):
        obj.activa = True
        return "Cuenta reactivada."


# --- categorías ---------------------------------------------------------------------------------

class Categorias(Seccion):
    clave, titulo = "categorias", "Categorías"
    ayuda = ("Hay dos niveles. La categoría principal agrupa (por ejemplo Alimentación) y sus subcategorías son el detalle "
             "(Carnes, Huevos, Verduras…). Al registrar un gasto eliges la categoría y, si tiene, su subcategoría. "
             "Para crear una subcategoría usa «+ Subcategoría» en la fila de su categoría, o abajo elige «Es subcategoría de».")
    columnas = ["Categoría", "Nivel", "Tipo", "Presupuesto sugerido", "Estado"]
    modelo = Categoria

    def filas(self):
        cats = sorted(Categoria.query.all(), key=lambda c: (not c.activa, c.tipo, (c.padre or c).nombre, c.padre is not None, c.nombre))
        return [_fila(c.id, [("↳ " if c.padre else "") + f"{c.icono} {c.nombre}",
                             f"Subcategoría de {c.padre.nombre}" if c.padre else
                             (f"Categoría principal · {len(c.subcategorias)} subcategoría{'' if len(c.subcategorias) == 1 else 's'}"
                              if c.subcategorias else "Categoría principal"),
                             c.tipo.capitalize(),
                             clp(c.presupuesto_sugerido) if c.presupuesto_sugerido else "—",
                             "Activa" if c.activa else "Archivada"], c.activa,
                      sub_de=c.id if (c.padre_id is None and c.activa) else None) for c in cats]

    def campos(self, obj=None):
        return [
            campo("nombre", "Nombre", requerido=True),
            campo("tipo", "Tipo", "select", [(t, t.capitalize()) for t in TIPOS_CATEGORIA], True),
            campo("padre_id", "Es subcategoría de", "select",
                  [("", "— Ninguna: es una categoría principal —")] + [
                      (str(c.id), f"{c.icono} {c.nombre}") for c in
                      Categoria.query.filter(Categoria.padre_id.is_(None), Categoria.activa.is_(True),
                                             Categoria.id != (obj.id if obj else 0)).order_by(Categoria.nombre)],
                  ayuda="Elige una categoría para que esta sea su subcategoría (del mismo tipo). Vacío = categoría principal."),
            campo("icono", "Ícono (emoji)", "emoji", ayuda="Elige entre todos los emojis (con buscador) o pega uno directamente."),
            campo("color", "Color", "color"),
            campo("presupuesto_sugerido", "Presupuesto sugerido mensual", "monto"),
        ]

    def valores(self, obj):
        if obj is None:
            return {"tipo": "gasto", "color": "#64748b", "icono": "🏷️"}
        return {"nombre": obj.nombre, "tipo": obj.tipo, "icono": obj.icono, "color": obj.color,
                "padre_id": obj.padre_id or "", "presupuesto_sugerido": obj.presupuesto_sugerido or ""}

    def guardar(self, obj, form):
        nombre = v.requerido(form.get("nombre"), "Nombre", 80)
        tipo = v.una_de(form.get("tipo"), "Tipo", TIPOS_CATEGORIA)
        color = (form.get("color") or "#64748b").strip()
        if len(color) != 7 or not color.startswith("#"):
            raise ErrorValidacion("Color: formato inválido.")
        padre = None
        if (form.get("padre_id") or "").strip():
            padre = db.session.get(Categoria, int(form["padre_id"])) if str(form["padre_id"]).isdigit() else None
            if padre is None or padre.padre_id is not None or (obj is not None and padre.id == obj.id):
                raise ErrorValidacion("Es subcategoría de: elige una categoría principal válida.")
            if padre.tipo != tipo:
                raise ErrorValidacion("Es subcategoría de: debe ser del mismo tipo (ingreso o gasto).")
            if obj is not None and obj.subcategorias:
                raise ErrorValidacion("Esta categoría ya tiene subcategorías: no puede quedar dentro de otra.")
        elif obj is not None and obj.subcategorias and tipo != obj.tipo:
            raise ErrorValidacion("Esta categoría tiene subcategorías: no puedes cambiarle el tipo.")
        nueva = obj is None
        if nueva:
            obj = Categoria()
            db.session.add(obj)
        obj.padre = padre
        obj.nombre, obj.tipo, obj.color = nombre, tipo, color
        obj.icono = (form.get("icono") or "").strip()[:16] or "🏷️"
        obj.presupuesto_sugerido = v.monto_opcional(form.get("presupuesto_sugerido"), "Presupuesto sugerido")
        return "Categoría creada." if nueva else "Categoría actualizada."

    def borrar(self, obj):
        if any(s.activa for s in obj.subcategorias):
            raise ErrorValidacion("Esta categoría tiene subcategorías: sácalas de ella (o elimínalas) primero.")
        en_uso = (Movimiento.query.filter_by(categoria_id=obj.id).first()
                  or GastoProgramado.query.filter_by(categoria_id=obj.id).first()
                  or IngresoProgramado.query.filter_by(categoria_id=obj.id).first())
        if en_uso:
            obj.activa = False
            return "Categoría archivada: se conserva en el historial pero ya no se ofrece al registrar."
        db.session.delete(obj)
        return "Categoría eliminada."

    def reactivar(self, obj):
        obj.activa = True
        return "Categoría reactivada."


# --- tarjetas -----------------------------------------------------------------------------------

class Tarjetas(Seccion):
    clave, titulo = "tarjetas", "Tarjetas de crédito"
    ayuda = ("Cada tarjeta solo necesita su día de cierre: con él te aviso cuánto pagar antes del cierre. "
             "El cupo se edita directamente en la pantalla Tarjetas.")
    columnas = ["Tarjeta", "Banco", "Día de cierre", "Estado"]
    modelo = TarjetaCredito

    def filas(self):
        tarjetas = sorted(TarjetaCredito.query.all(), key=lambda t: (not t.activa, t.id))
        return [_fila(t.id, [t.nombre, t.banco or "", f"día {t.dia_cierre}" if t.dia_cierre else "—",
                             "Activa" if t.activa else "Archivada"], t.activa) for t in tarjetas]

    def campos(self, obj=None):
        return [
            campo("nombre", "Nombre", requerido=True),
            campo("banco", "Banco"),
            campo("dia_cierre", "Día de cierre", "dia", requerido=True,
                  ayuda="El día del mes en que cierra el periodo; si el mes es más corto se usa su último día."),
        ]

    def valores(self, obj):
        if obj is None:
            return {}
        return {"nombre": obj.nombre, "banco": obj.banco or "", "dia_cierre": obj.dia_cierre or ""}

    def guardar(self, obj, form):
        datos = {
            "nombre": v.requerido(form.get("nombre"), "Nombre", 80),
            "banco": v.opcional(form.get("banco"), "Banco", 80),
            "dia_cierre": v.dia_del_mes(form.get("dia_cierre"), "Día de cierre"),
        }
        nueva = obj is None
        if nueva:
            obj = TarjetaCredito(cupo_total=0, cupo_utilizado_inicial=0)
            db.session.add(obj)
        for clave, valor in datos.items():
            setattr(obj, clave, valor)
        return "Tarjeta creada: define su cupo en la pantalla Tarjetas." if nueva else "Tarjeta actualizada."

    def borrar(self, obj):
        usada = (Movimiento.query.filter_by(tarjeta_id=obj.id).first() or CompraTarjeta.query.filter_by(tarjeta_id=obj.id).first()
)
        if usada:
            obj.activa = False
            return "Tarjeta archivada: conserva su historial pero ya no aparece en formularios ni totales."
        db.session.delete(obj)
        return "Tarjeta eliminada."

    def reactivar(self, obj):
        obj.activa = True
        return "Tarjeta reactivada."


# --- créditos -----------------------------------------------------------------------------------

class Creditos(Seccion):
    clave, titulo = "creditos", "Créditos (hipotecario y consumo)"
    ayuda = ("La cuota se genera cada mes como gasto pendiente y cuenta como comprometido. Al pagarla, ingresas el monto "
             "real. La cuota completa es gasto (no separo capital de interés) y el saldo lo actualizas tú desde tu "
             "cartola. Si la cuota es en UF, define el valor de la UF en Parámetros.")
    columnas = ["Crédito", "Tipo", "Cuota", "Cuotas pagadas", "Saldo", "Estado"]
    modelo = Credito

    def filas(self):
        valor_uf = ajustes.valor_uf()
        filas = []
        for c in sorted(Credito.query.all(), key=lambda c: (not c.activo, c.tipo, c.nombre)):
            if c.moneda == "UF":
                aprox = uf.uf_a_clp(c.cuota, valor_uf)
                cuota = f"{uf.entero_a_texto(c.cuota, uf.DECIMALES_UF)} UF" + (f" ≈ {clp(aprox)}" if valor_uf else " (define la UF)")
            else:
                cuota = clp(c.cuota)
            estado = ("Archivado" if not c.activo else "Pagado completo" if c.cuotas_restantes == 0 else "Vigente")
            filas.append(_fila(c.id, [f"{c.nombre}" + (f" · {c.acreedor}" if c.acreedor else ""), c.tipo.capitalize(), cuota,
                                      f"{c.cuotas_pagadas} de {c.cuotas_total}", clp(c.saldo), estado], c.activo))
        return filas

    def campos(self, obj=None):
        return [
            campo("nombre", "Nombre", requerido=True),
            campo("tipo", "Tipo", "select", [(t, t.capitalize()) for t in TIPOS_CREDITO], True),
            campo("acreedor", "Banco o acreedor"),
            campo("moneda", "Moneda de la cuota", "select", [(m, m) for m in MONEDAS_CREDITO], True),
            campo("cuota", "Cuota mensual", "decimal", requerido=True,
                  ayuda="En pesos enteros, o en UF con decimales (ej. 12,5)."),
            campo("dia_vencimiento", "Día de vencimiento", "dia", requerido=True),
            campo("cuotas_total", "Cuotas totales", "numero", requerido=True),
            campo("cuotas_pagadas", "Cuotas ya pagadas", "numero"),
            campo("saldo", "Saldo pendiente aproximado", "monto", ayuda="Cópialo de tu cartola; la app no lo calcula."),
            campo("tasa", "Tasa mensual (%) — informativa", "decimal"),
            campo("cuenta_id", "Se paga desde", "select", _opciones_cuentas()),
        ]

    def valores(self, obj):
        if obj is None:
            principal = Cuenta.query.filter_by(tipo="principal", activa=True).first()
            return {"tipo": "hipotecario", "moneda": "CLP", "cuotas_pagadas": "0",
                    "cuenta_id": str(principal.id) if principal else ""}
        cuota = uf.entero_a_texto(obj.cuota, uf.DECIMALES_UF) if obj.moneda == "UF" else obj.cuota
        return {"nombre": obj.nombre, "tipo": obj.tipo, "acreedor": obj.acreedor or "", "moneda": obj.moneda,
                "cuota": cuota, "dia_vencimiento": obj.dia_vencimiento, "cuotas_total": obj.cuotas_total,
                "cuotas_pagadas": obj.cuotas_pagadas, "saldo": obj.saldo,
                "tasa": uf.entero_a_texto(obj.tasa_interes_mensual, 2) if obj.tasa_interes_mensual is not None else "",
                "cuenta_id": str(obj.cuenta_id or "")}

    def guardar(self, obj, form):
        moneda = v.una_de(form.get("moneda"), "Moneda", MONEDAS_CREDITO)
        if moneda == "UF":
            try:
                cuota = uf.texto_a_entero(form.get("cuota"), uf.DECIMALES_UF)
            except ValueError as error:
                raise ErrorValidacion(f"Cuota: {error}.")
            if cuota <= 0:
                raise ErrorValidacion("Cuota: debe ser mayor a 0.")
        else:
            cuota = v.monto(form.get("cuota"), "Cuota")
        cuotas_total = v.entero(form.get("cuotas_total"), "Cuotas totales", 1, 600)
        datos = {
            "nombre": v.requerido(form.get("nombre"), "Nombre", 80),
            "tipo": v.una_de(form.get("tipo"), "Tipo", TIPOS_CREDITO),
            "acreedor": v.opcional(form.get("acreedor"), "Acreedor", 80),
            "moneda": moneda, "cuota": cuota,
            "dia_vencimiento": v.dia_del_mes(form.get("dia_vencimiento"), "Día de vencimiento"),
            "cuotas_total": cuotas_total,
            "cuotas_pagadas": v.entero(form.get("cuotas_pagadas") or "0", "Cuotas pagadas", 0, cuotas_total),
            "saldo": v.monto(form.get("saldo") or "0", "Saldo", minimo=0),
            "tasa_interes_mensual": _tasa(form.get("tasa")),
        }
        cuenta = _cuenta_o_none(form.get("cuenta_id"), "Cuenta de pago")
        nuevo = obj is None
        if nuevo:
            obj = Credito()
            db.session.add(obj)
        for clave, valor in datos.items():
            setattr(obj, clave, valor)
        obj.cuenta_id = cuenta.id if cuenta else None
        programados.sincronizar_gasto_de_credito(obj)
        db.session.flush()
        programados.generar_instancias(fechas.mes_clave(hoy()))
        return "Crédito creado: su cuota ya aparece en Gastos programados." if nuevo else "Crédito actualizado."

    def borrar(self, obj):
        gp = obj.gasto_programado
        if gp is not None:
            for inst in list(gp.instancias):
                if inst.estado == "pendiente":
                    db.session.delete(inst)
        pagadas = gp is not None and any(i.estado == "pagado" for i in gp.instancias)
        if pagadas:
            obj.activo = False
            gp.activo = False
            return "Crédito archivado: conserva sus pagos pero ya no genera cuotas ni suma deuda."
        db.session.delete(obj)
        db.session.flush()
        if gp is not None:
            db.session.delete(gp)
        return "Crédito eliminado."

    def reactivar(self, obj):
        obj.activo = True
        programados.sincronizar_gasto_de_credito(obj)
        db.session.flush()
        programados.generar_instancias(fechas.mes_clave(hoy()))
        return "Crédito reactivado."


# --- ingresos recurrentes ------------------------------------------------------------------------

class Ingresos(Seccion):
    clave, titulo = "ingresos", "Ingresos recurrentes"
    ayuda = ("Tu sueldo u otros ingresos que se repiten. Cuentan como «esperados» del mes hasta que los marques como "
             "recibidos (desde el Dashboard). El día (o el último día hábil) define cuántos días faltan para tu próximo ingreso. "
             "Si el monto varía, escribe uno aproximado: al marcarlo como recibido pones el real.")
    columnas = ["Ingreso", "Monto", "Día", "Llega a", "Estado"]
    modelo = IngresoProgramado

    def filas(self):
        return [_fila(i.id, [i.nombre, clp(i.monto), i.cuando, i.cuenta.nombre if i.cuenta else "—",
                             "Activo" if i.activo else "Archivado"], i.activo)
                for i in sorted(IngresoProgramado.query.all(), key=lambda i: (not i.activo, i.ultimo_dia_habil, i.dia))]

    def campos(self, obj=None):
        categorias = Categoria.query.filter_by(tipo="ingreso", activa=True).order_by(Categoria.nombre).all()
        return [
            campo("nombre", "Nombre", requerido=True),
            campo("monto", "Monto mensual aproximado", "monto", requerido=True),
            campo("ultimo_dia_habil", "Llega el último día hábil del mes", "check",
                  ayuda="Lunes a viernes; los feriados no se consideran. Si lo marcas, no necesitas el día."),
            campo("dia", "Día del mes en que llega", "dia", ayuda="Solo si no es el último día hábil."),
            campo("cuenta_id", "Cuenta destino", "select", _opciones_cuentas(), True),
            campo("categoria_id", "Categoría", "select", [(str(c.id), f"{c.icono} {c.nombre}") for c in categorias], True),
        ]

    def valores(self, obj):
        if obj is None:
            principal = Cuenta.query.filter_by(tipo="principal", activa=True).first()
            return {"cuenta_id": str(principal.id) if principal else ""}
        return {"nombre": obj.nombre, "monto": obj.monto, "dia": "" if obj.ultimo_dia_habil else obj.dia,
                "ultimo_dia_habil": obj.ultimo_dia_habil, "cuenta_id": str(obj.cuenta_id or ""),
                "categoria_id": str(obj.categoria_id or "")}

    def guardar(self, obj, form):
        cuenta = _cuenta_o_none(form.get("cuenta_id"), "Cuenta destino")
        if cuenta is None:
            raise ErrorValidacion("Cuenta destino: elige una cuenta.")
        categoria = db.session.get(Categoria, int(form["categoria_id"])) if (form.get("categoria_id") or "").isdigit() else None
        if categoria is None or categoria.tipo != "ingreso":
            raise ErrorValidacion("Categoría: elige una categoría de ingreso.")
        habil = form.get("ultimo_dia_habil") == "1"
        datos = {"nombre": v.requerido(form.get("nombre"), "Nombre", 80), "monto": v.monto(form.get("monto"), "Monto"),
                 "ultimo_dia_habil": habil, "dia": 31 if habil else v.dia_del_mes(form.get("dia"), "Día"), "cuenta_id": cuenta.id, "categoria_id": categoria.id}
        nuevo = obj is None
        if nuevo:
            obj = IngresoProgramado()
            db.session.add(obj)
        for clave, valor in datos.items():
            setattr(obj, clave, valor)
        return "Ingreso recurrente creado." if nuevo else "Ingreso recurrente actualizado."

    def borrar(self, obj):
        if Movimiento.query.filter_by(ingreso_programado_id=obj.id).first():
            obj.activo = False
            return "Ingreso archivado: conserva su historial y deja de proyectarse."
        db.session.delete(obj)
        return "Ingreso recurrente eliminado."

    def reactivar(self, obj):
        obj.activo = True
        return "Ingreso reactivado."


# --- parámetros ---------------------------------------------------------------------------------

class Parametros(Seccion):
    clave, titulo = "parametros", "Parámetros"
    ayuda = ("El ahorro planificado se descuenta del disponible real cada mes. La UF no se consulta por internet: "
             "escribe su valor cuando quieras actualizar las cuotas en UF.")
    solo_formulario = True

    def campos(self, obj=None):
        fecha = ajustes.obtener(ajustes.VALOR_UF_FECHA)
        return [
            campo("ahorro_mensual", "Ahorro mensual planificado", "monto",
                  ayuda="Se aparta cada mes antes de calcular cuánto puedes gastar."),
            campo("ventana_promedio", "Meses para estimar luz, agua, gas…", "select", requerido=True,
                  opciones=[(str(n), f"Promedio de los últimos {n} meses pagados") for n in VENTANAS_PROMEDIO],
                  ayuda="Con ese promedio se estima cada gasto variable recurrente."),
            campo("valor_uf", "Valor de la UF ($)", "decimal",
                  ayuda=f"Última actualización: {fecha or 'nunca'}. Ej.: 39.123,45"),
        ]

    def valores(self, obj):
        valor = ajustes.valor_uf()
        return {"ahorro_mensual": ajustes.ahorro_mensual(), "ventana_promedio": ajustes.ventana_promedio(),
                "valor_uf": uf.entero_a_texto(valor, uf.DECIMALES_VALOR_UF) if valor else ""}

    def guardar(self, obj, form):
        ahorro = v.monto(form.get("ahorro_mensual") or "0", "Ahorro mensual", minimo=0)
        texto = (form.get("valor_uf") or "").strip()
        try:
            valor = uf.texto_a_entero(texto, uf.DECIMALES_VALOR_UF) if texto else 0
        except ValueError as error:
            raise ErrorValidacion(f"Valor de la UF: {error}.")
        ventana = int(v.una_de(form.get("ventana_promedio") or str(VENTANA_POR_DEFECTO), "Meses para estimar",
                               [str(n) for n in VENTANAS_PROMEDIO]))
        ajustes.guardar(ajustes.AHORRO_MENSUAL, ahorro)
        ajustes.guardar(ajustes.VENTANA_PROMEDIO, ventana)
        if valor != ajustes.valor_uf():
            ajustes.guardar(ajustes.VALOR_UF, valor)
            ajustes.guardar(ajustes.VALOR_UF_FECHA, hoy().isoformat())
        db.session.flush()
        programados.generar_instancias(fechas.mes_clave(hoy()))  # refresca los estimados de cuotas en UF
        return "Parámetros guardados."


SECCIONES = {s.clave: s for s in (Cuentas(), Categorias(), Tarjetas(), Creditos(), Ingresos(), Parametros())}


def _obtener(clave):
    seccion = SECCIONES.get(clave)
    if seccion is None:
        abort(404)
    return seccion


def _render(seccion, valores, editando=None):
    return render_template(
        "configuracion/seccion.html", secciones=SECCIONES.values(), s=seccion, filas=seccion.filas(),
        campos=seccion.campos(editando), valores=valores, editando=editando,
        # las secciones con lista muestran el formulario solo al editar o agregar (se abre en una ventana)
        mostrar_formulario=(seccion.solo_formulario or editando is not None or request.method == "POST"
                            or bool(request.args.get("nueva") or request.args.get("padre"))))


@bp.route("/")
def indice():
    return redirect(url_for("configuracion.seccion", clave="cuentas"))


@bp.route("/tema")
def tema():
    """Modo claro, oscuro o automático. La elección se guarda en el navegador (no en la base): ver static/js/tema_config.js."""
    return render_template("configuracion/tema.html", secciones=SECCIONES.values(), pagina_actual="tema")


@bp.route("/<clave>")
def seccion(clave):
    s = _obtener(clave)
    editando = db.session.get(s.modelo, request.args.get("editar", type=int)) if (s.modelo and request.args.get("editar")) else None
    valores = s.valores(editando)
    if clave == "categorias" and editando is None and request.args.get("padre"):  # «+ Subcategoría» desde la fila
        padre = db.session.get(Categoria, request.args.get("padre", type=int))
        if padre is not None:
            valores = {**valores, "padre_id": padre.id, "tipo": padre.tipo}
    return _render(s, valores, editando)


@bp.route("/<clave>/guardar", methods=["POST"])
def guardar(clave):
    s = _obtener(clave)
    editando = db.session.get(s.modelo, request.form.get("id", type=int)) if (s.modelo and request.form.get("id")) else None
    try:
        mensaje = s.guardar(editando, request.form)
        db.session.commit()
        flash(mensaje, "ok")
        return redirect(url_for("configuracion.seccion", clave=clave))
    except ErrorValidacion as error:
        db.session.rollback()
        flash(str(error), "error")
        return _render(s, request.form, editando)


def _accion(clave, id, metodo):
    s = _obtener(clave)
    obj = db.get_or_404(s.modelo, id)
    try:
        flash(getattr(s, metodo)(obj), "ok")
        db.session.commit()
    except ErrorValidacion as error:
        db.session.rollback()
        flash(str(error), "error")
    return redirect(url_for("configuracion.seccion", clave=clave))


@bp.route("/<clave>/<int:id>/eliminar", methods=["POST"])
def eliminar(clave, id):
    return _accion(clave, id, "borrar")


@bp.route("/<clave>/<int:id>/reactivar", methods=["POST"])
def reactivar(clave, id):
    return _accion(clave, id, "reactivar")
