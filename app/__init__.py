"""Factory de la aplicación Flask (Control de Finanzas Personales)."""
import os
from datetime import timedelta
from pathlib import Path

from flask import Flask, Response, redirect, request, session, url_for
from sqlalchemy import func

from .db import db

RAIZ = Path(__file__).resolve().parent.parent

MESES_ES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
            "septiembre", "octubre", "noviembre", "diciembre"]


def url_de_base(url: str | None) -> str | None:
    """Normaliza la URL de Postgres (Supabase la entrega como postgres:// o postgresql://) para usar el driver psycopg 3."""
    if not url:
        return None
    for prefijo in ("postgres://", "postgresql://"):
        if url.startswith(prefijo):
            return "postgresql+psycopg://" + url[len(prefijo):]
    return url


def crear_app(config: dict | None = None) -> Flask:
    app = Flask(__name__)
    url_nube = url_de_base(os.environ.get("DATABASE_URL"))
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "finanzas-local-sin-login"),
        RESPALDOS_DIR=str(RAIZ / "data" / "respaldos"),
    )
    if url_nube:
        # En la nube (Supabase/Postgres): sin archivos locales. Se reutiliza la conexión mientras el servidor esté despierto
        # (abrir una nueva en cada visita cuesta ~0,3 s); se verifica antes de usarla y se renueva cada 4 minutos para que
        # nunca quede una conexión muerta. El pooler de Supabase reparte las conexiones reales.
        app.config.update(
            SQLALCHEMY_DATABASE_URI=url_nube, DB_ARCHIVO=None,
            SQLALCHEMY_ENGINE_OPTIONS={
                "pool_size": 1, "max_overflow": 4, "pool_pre_ping": True, "pool_recycle": 240,
                "connect_args": {"prepare_threshold": None},  # el pooler de Supabase no admite sentencias preparadas
            },
        )
    else:
        (RAIZ / "data").mkdir(exist_ok=True)
        app.config.update(
            SQLALCHEMY_DATABASE_URI="sqlite:///" + (RAIZ / "data" / "finanzas.db").as_posix(),
            DB_ARCHIVO=str(RAIZ / "data" / "finanzas.db"),
        )
    app.config.update(
        PASSWORD_HASH=os.environ.get("APP_PASSWORD_HASH") or None,
        PERMANENT_SESSION_LIFETIME=timedelta(days=90),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",           # el navegador no manda la sesión en envíos desde otros sitios
        SESSION_COOKIE_SECURE=bool(url_nube),    # en la nube solo viaja por HTTPS
    )
    if config:
        app.config.update(config)
    # Se pide contraseña en la nube (siempre) o si hay una configurada. Local y sin contraseña: abierto, como antes.
    app.config["LOGIN_REQUERIDO"] = bool(url_nube) or bool(app.config.get("PASSWORD_HASH"))
    if url_nube and app.config["SECRET_KEY"] == "finanzas-local-sin-login" and not app.config.get("TESTING"):
        raise RuntimeError("En la nube hay que definir SECRET_KEY (una frase larga y aleatoria) en las variables de entorno.")

    db.init_app(app)
    from . import models  # noqa: F401  (registra las tablas)

    from .routes import acceso, ahorro, configuracion, dashboard, movimientos, presupuesto, programados, pwa, respaldos, tarjetas
    for modulo in (acceso, dashboard, movimientos, programados, tarjetas, presupuesto, ahorro, configuracion, respaldos, pwa):
        app.register_blueprint(modulo.bp)
    _exigir_ingreso(app)

    _registrar_filtros(app)
    _registrar_contexto(app)

    with app.app_context():
        db.create_all()
        from .migraciones import migrar
        migrar(db.engine)  # agrega columnas nuevas a bases creadas con versiones anteriores
        if not app.config.get("TESTING") and app.config.get("DB_ARCHIVO"):  # el respaldo en archivo solo existe con SQLite local
            _respaldo_diario(app)
    return app


def _exigir_ingreso(app: Flask) -> None:
    """Todas las páginas piden la contraseña, salvo la de ingreso, los archivos estáticos (css/js) y los tres archivos de la app instalable (manifiesto, service worker, sin conexión)."""
    from .services import acceso

    LIBRES = {None, "static", "acceso.ingresar", "pwa.manifest", "pwa.sw", "pwa.sin_conexion"}

    @app.before_request
    def exigir_ingreso():
        if not app.config["LOGIN_REQUERIDO"] or request.endpoint in LIBRES:
            return None
        hash_contrasena = app.config.get("PASSWORD_HASH")
        if not hash_contrasena:  # en la nube sin contraseña configurada: cerrado por defecto
            return redirect(url_for("acceso.ingresar"))
        if session.get("ingreso") == acceso.huella(hash_contrasena):
            return None
        siguiente = request.full_path.rstrip("?") if request.method == "GET" else "/"
        return redirect(url_for("acceso.ingresar", siguiente=siguiente))


def _respaldo_diario(app: Flask) -> None:
    """Una copia automática por día de la base real. Si falla, la aplicación sigue funcionando."""
    from .reloj import ahora
    from .services import respaldos
    try:
        respaldos.respaldo_diario(Path(app.config["DB_ARCHIVO"]), Path(app.config["RESPALDOS_DIR"]), ahora())
    except Exception as error:  # noqa: BLE001  (un respaldo fallido no debe impedir usar la app)
        app.logger.warning("No se pudo crear el respaldo diario: %s", error)


def _registrar_filtros(app: Flask) -> None:
    from .services import formato, uf

    app.jinja_env.filters["clp"] = formato.clp
    app.jinja_env.filters["miles"] = formato.miles
    app.jinja_env.filters["uf_texto"] = lambda v: uf.entero_a_texto(v, uf.DECIMALES_UF)
    app.jinja_env.filters["valor_uf_texto"] = lambda v: uf.entero_a_texto(v, uf.DECIMALES_VALOR_UF)
    app.jinja_env.filters["tasa_texto"] = lambda v: "" if v is None else uf.entero_a_texto(v, 2)
    app.jinja_env.filters["fecha_corta"] = lambda f: f.strftime("%d/%m/%Y") if f else ""
    app.jinja_env.filters["dia_mes"] = lambda f: f"{f.day} {MESES_ES[f.month - 1][:3]}"

    def mes_nombre(clave: str) -> str:
        año, mes = clave.split("-")
        return f"{MESES_ES[int(mes) - 1].capitalize()} {año}"

    app.jinja_env.filters["mes_nombre"] = mes_nombre


def _registrar_contexto(app: Flask) -> None:
    from .models import Categoria, Cuenta, Movimiento, TarjetaCredito
    from .reloj import hoy
    from .services import consultas, fechas

    ORDEN_TIPO = {"principal": 0, "ahorro": 1, "efectivo": 2}

    @app.context_processor
    def contexto_comun():
        cuentas = sorted(Cuenta.query.filter_by(activa=True).all(), key=lambda c: (ORDEN_TIPO.get(c.tipo, 9), c.nombre))
        usos = dict(db.session.query(Movimiento.categoria_id, func.count(Movimiento.id)).group_by(Movimiento.categoria_id))
        categorias = sorted(Categoria.query.filter_by(tipo="gasto", activa=True).all(),
                            key=lambda c: (-usos.get(c.id, 0), c.nombre))
        principal = next((c for c in cuentas if c.tipo == "principal"), cuentas[0] if cuentas else None)
        tarjetas_activas = TarjetaCredito.query.filter_by(activa=True).order_by(TarjetaCredito.id).all()
        return {
            "tarjetas_activas": tarjetas_activas, "cuentas_activas": cuentas, "categorias_rapido": categorias, "cuenta_principal": principal,
            "login_activo": app.config["LOGIN_REQUERIDO"], "hoy": hoy(), "mes_actual": fechas.mes_clave(hoy()), "mes_activo": consultas.mes_activo(hoy()),
        }
