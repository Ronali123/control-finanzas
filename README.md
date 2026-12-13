# Control de Finanzas Personales

Aplicación web **local** (Flask + SQLite) para responder una sola pregunta:

> ¿Cuánto puedo gastar todavía este mes (y por día) sin comprometer mis pagos ni mi ahorro?

Sin login, sin servicios externos: todo corre en `http://127.0.0.1:5000` y los datos viven en `data/finanzas.db`.

## Estado

- **Fase 1 (MVP): terminada.** Cuentas, categorías, ingresos, gastos, transferencias, gastos fijos programados, créditos
  hipotecario y de consumo (cuota en pesos o en UF), registro rápido y dashboard con disponible real y por día.
- **Fase 3 (tarjetas de crédito): terminada y luego simplificada.** Compras al contado y en cuotas y aviso de cuánto pagar
  antes del cierre. Ya **no maneja intereses** (tasas, CAE, rotativo, pago mínimo, estados de cuenta): la tarjeta solo tiene su
  **día de cierre** y su cupo.
- **Fase 2 (variables recurrentes y presupuesto): terminada.** Luz, agua y gas con monto estimado por promedio, historial por
  servicio, presupuesto mensual por categoría con barras de colores, copia del mes anterior y semáforo del mes.
- Pendiente: Fase 4 (metas, reportes y gráficos) y Fase 5 (importación/exportación, respaldos y alertas).

## Cómo usarla

```bash
python -m venv .venv                      # una sola vez
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python seed.py              # datos de ejemplo (solo si la base está vacía)
.venv\Scripts\python run.py               # http://127.0.0.1:5000
.venv\Scripts\python -m pytest            # pruebas
```

- `python seed.py --reset` **borra la base** y recarga los datos de ejemplo.
- Si ya tienes datos de una versión anterior, **no necesitas hacer nada**: al arrancar, la app agrega sola las columnas y tablas
  nuevas sin tocar lo que ya cargaste (`app/migraciones.py`). Aun así, antes de actualizar conviene copiar `data/finanzas.db`.
- Variables opcionales: `PORT` (puerto, por defecto 5000) y `DEBUG=1`.
- Si cambias plantillas o código con el servidor corriendo, reinícialo (sin `DEBUG` no recarga solo).

## Pantallas

| Pantalla | Para qué sirve |
|---|---|
| **Dashboard** | Disponible real del mes y **saldo en banco** (para compararlo con tu banco), gasto del mes **por categoría principal** (con presupuesto y subcategorías), cómo se calcula, ingresos esperados, **pagar la tarjeta antes del cierre**, torta por categoría, próximos vencimientos (incluye pagos de tarjeta), cuentas, deudas y últimos movimientos. |
| **Movimientos** (maqueta C) | Tres cifras del mes (ingresos, gastos, transferencias) que **filtran por tipo** al tocarlas; categorías generales al costado con su total (elegir una incluye sus subcategorías); «Cuenta y otros filtros» (mes, tipo, categoría exacta, cuenta); lista con barra proporcional y editar/eliminar; **alta rápida** de un gasto (fija abajo en escritorio, al final en el celular). En el formulario completo eliges **Pagar con: Cuenta o Tarjeta** (contado o en cuotas). |
| **Gastos programados** (maqueta A) | Tres totales del mes (pendiente, pagado, total estimado) y la tabla del mes: el botón **Pagar** abre la confirmación **dentro de la fila** (monto real, fecha y «Pagar con» una cuenta o una tarjeta; una a la vez; Esc o Cancelar la cierran), «Deshacer» revierte el pago y los variables tienen «Historial». La lista de gastos programados (editar, eliminar, reactivar) está en un plegable debajo. |
| **Tarjetas** (maqueta B) | Una pestaña por tarjeta y dos columnas: a la izquierda el **cupo** (barra, cupo total y utilizado editables), lo **caducado** y el **ciclo de facturación** (cierre anterior, hoy, próximo cierre); a la derecha las **compras al contado** del ciclo (total, pagado y por pagar antes del cierre), las **compras en cuotas** con su avance y las cuotas por cierre, el formulario **Pagar la tarjeta** (*monto de facturación* o *pago anticipado*) y los últimos pagos. «Compra con tarjeta» abre el formulario de gasto. En el celular las dos columnas pasan a una. |
| **Presupuesto** (maqueta A) | Resumen arriba (gastado del presupuesto, % y semáforo del mes con la línea del avance de los días) y tabla editable por categoría: monto, gastado, barra de avance (verde < 70 %, amarillo 70–90 %, rojo > 90 %), % y lo que queda. Arriba: «Copiar mes anterior», «Usar sugeridos» y «Guardar cambios». |
| **Configuración** (maqueta A) | Menú de secciones a la izquierda (en el celular pasa a una fila de botones): cuentas, categorías, tarjetas (nombre, banco y día de cierre), créditos, ingresos recurrentes, parámetros, **Tema** (automático, claro u oscuro; se guarda en el navegador) y **Respaldos**. |
| **+ Gasto** (botón flotante) | Registro rápido: monto, categoría, cuenta o tarjeta (contado o cuotas); la fecha es hoy. |

**En el celular** (≤ 760 px): menú lateral que se esconde (botón ☰), botones solo con ícono (el nombre queda en el título y para lectores de pantalla), objetivos táctiles de 44 px, filtros de Movimientos plegables y las tablas de Movimientos, Gastos programados y Presupuesto se muestran como tarjetas. El botón «+ Gasto» queda siempre visible, con espacio libre al final de cada página.

Las acciones de cada registro (editar, eliminar, pagar, deshacer, reactivar) son **íconos** con su nombre al pasar el cursor y como etiqueta para lectores de pantalla.

## Gastos variables recurrentes y presupuesto

- **Variable recurrente (luz, agua, gas):** se crea en *Gastos programados* eligiendo el tipo «Variable». Cada mes aparece
  «pendiente» con el **promedio de los últimos 3 meses pagados** (se cambia a 6 o 12 en *Configuración → Parámetros*). Sin meses
  pagados usa el **estimado inicial** que escribiste. Al pagar ingresas el monto real y se muestra la diferencia; el ícono de
  barras abre el **historial** del servicio (estimado vs. pagado por mes). El estimado pendiente cuenta como comprometido.
- **Presupuesto por categoría:** pantalla *Presupuesto*, un monto por categoría y mes (vacío = sin presupuesto). El gasto de
  cada categoría es el mismo de la torta del dashboard (incluye compras con tarjeta por su categoría), hasta hoy.
- **Semáforo del mes** (dashboard y Presupuesto): % del presupuesto ya gastado vs. % de días transcurridos; verde si vas por
  debajo o igual, amarillo hasta +10 puntos, rojo sobre eso. Solo mide las categorías que tienen presupuesto.

## Mes que afecta (el mes no tiene que ser el del calendario)

Cada movimiento (gasto, ingreso, transferencia, pago de tarjeta) tiene su **fecha** real y el **mes que afecta**. Por defecto es el
mes de la fecha, pero puedes cambiarlo: el sueldo del 25/10 que paga noviembre se marca con «Mes que afecta» = noviembre.

- Al marcar un ingreso como recibido en el Dashboard eliges la fecha y el mes que afecta (desde el día 20 se sugiere el mes siguiente).
- Un gasto programado pertenece al mes de su instancia: pagarlo en octubre no lo cambia de mes.
- Movimientos, Presupuesto y Dashboard muestran **todo lo que pertenece al mes elegido**, aunque ocurriera en otro mes del calendario.
- El Dashboard abre en el **mes activo**: el de hoy, o uno posterior si ya recibiste un ingreso que lo paga. Con ◀ ▶ navegas entre meses.
  El dashboard ya no muestra el «disponible por día» (el cálculo sigue en `services/disponible.py`); en su lugar muestra el saldo en banco de la
  cuenta principal, solo para el mes activo, y una tarjeta por categoría principal con lo gastado en el mes seleccionado.
- Los gastos programados se generan para el mes en curso, el mes activo y el siguiente.

## Ahorro del mes (caja fuerte)

El ahorro mensual funciona como un gasto programado: mientras no lo resuelves resta del disponible como «planificado». En el Dashboard:

- **🔒 Guardar ahorro:** eliges monto real, cuenta de ahorro, fecha y mes que afecta. Crea una transferencia desde tu cuenta principal
  (no es gasto) y el ahorro queda «guardado». Desde entonces resta el monto real: si guardas más o menos que lo planificado,
  el disponible sube o baja por la diferencia.
- **No ahorrar este mes:** el ahorro del mes pasa a $0 y todo vuelve al disponible.
- Ambas opciones se pueden deshacer. Borrar la transferencia desde Movimientos también deshace el guardado.

## Pantalla Ahorro (otros bancos)

Maqueta B: a la izquierda el **total ahorrado**, una barra de cómo se reparte entre tus cuentas y la leyenda con cada saldo; a la derecha la lista «Dónde está tu ahorro» (tocar una cuenta la elige) y, debajo, la cuenta elegida con «Mover dinero» e historial. Son solo indicadores: **no afectan el disponible**. Acciones por cuenta:
enviar desde la cuenta principal, recibir dinero directo (depósito), sacar (retiro) y mover a la cuenta principal. Depósito y retiro son
tipos de movimiento propios que solo cambian el saldo (no son ingreso ni gasto). Para fijar el saldo de una cuenta: Configuración → Cuentas.

## Respaldos

Configuración → Respaldos. Al abrir la aplicación se guarda una copia automática por día en `data/respaldos/` (se conservan las últimas 14)
y puedes crear una manual con «Respaldar ahora» o descargar cualquiera. Para restaurar, cierra la aplicación y reemplaza `data/finanzas.db`
por una copia.

## Base en la nube (Supabase) — en preparación
La aplicación puede usar **Postgres (Supabase)** en vez del archivo local, para abrirla desde cualquier dispositivo con los mismos datos.
Se activa con la variable de entorno `DATABASE_URL` (cadena de conexión del *pooler* de Supabase); sin ella usa SQLite local como siempre.
- Con la base en la nube no hay respaldos en archivo: los hace Supabase (Database → Backups).
- La fecha de «hoy» y las horas usan la zona horaria de Chile (`America/Santiago`), no la del servidor.
- **Contraseña única:** en la nube la aplicación **siempre** pide contraseña (si no está configurada, queda cerrada); en tu computador
  sin contraseña sigue abierta como antes. Se configura con la variable `APP_PASSWORD_HASH`. Para generar el hash ejecuta
  `.venv\Scripts\python generar_contrasena.py` (pide la contraseña sin mostrarla; mínimo 10 caracteres). Para probarla en local, define
  esa variable antes de iniciar la aplicación.
  - Tras 5 intentos fallidos seguidos se bloquea el ingreso 15 minutos (aunque pongas la correcta).
  - La sesión dura 90 días en cada dispositivo; el botón «Salir» del menú la cierra. Si cambias la contraseña, las sesiones abiertas se cierran.
  - En la nube hay que definir también `SECRET_KEY` (frase larga y aleatoria); sin ella la aplicación no arranca.
- Traspaso de datos: `traspasar_a_supabase.py` copia `data/finanzas.db` a Supabase (pide la cadena en campo oculto, no duplica, activa RLS y verifica conteos). Ya se ejecutó una vez.
- Publicación en Vercel: `index.py` en la raíz (entrada WSGI que Vercel detecta sola; no usar `vercel.json` con reenvíos, pierde la ruta original) + `.vercelignore`. Variables de entorno en Vercel: `DATABASE_URL` (Transaction pooler, puerto 6543), `SECRET_KEY` (texto largo al azar) y `APP_PASSWORD_HASH` (se genera con `generar_contrasena.py`).
- Pendiente: app instalable (PWA).

## Categorías generales y subcategorías

En Configuración → Categorías hay dos niveles: la categoría principal (por ejemplo «Alimentación») y sus subcategorías (Carnes,
Huevos…). Crea una subcategoría con «+ Subcategoría» en la fila de su categoría, o edita una que ya tengas y elige «Es subcategoría de». Son dos niveles; los movimientos, presupuestos y gastos programados siguen apuntando
a la categoría de siempre, así que agrupar no cambia ningún dato. Al registrar un movimiento eliges primero la categoría principal y luego su subcategoría (si tiene).
Una general con subcategorías no se puede eliminar ni meter dentro de otra. Los totales por general llegarán con los reportes (Fase 4).

## Tarjetas de crédito: cómo funciona

La idea es comprar con la tarjeta y **pagar lo contado antes del cierre**, para que no se facture y no pagues intereses.

- **Configuración:** cada tarjeta solo necesita nombre, banco y **día de cierre**. El **cupo total y el cupo utilizado** se editan
  directamente en la pantalla *Tarjetas*: lo que escribes es el cupo de hoy y después se mueve solo (suben con compras y bajan con pagos).
- **Una pestaña por tarjeta:** arriba su ficha (próximo cierre y días que faltan, cupo) y debajo el **detalle de lo comprado al
  contado desde el último cierre**, con el total, lo ya pagado y **lo que falta pagar antes del cierre**.
- **Pagar:** el botón «Pagar» registra un **pago de tarjeta** desde la cuenta que elijas (monto sugerido: lo que falta del contado).
  Los pagos cubren primero las compras más antiguas del ciclo; pagar de más no deja saldo negativo.
- **Si no pagas antes del cierre:** lo contado que quedó sin pagar **pasa al estado de cuenta** (lo pagas el mes siguiente). Desde
  el día después del cierre deja de ser «por pagar» y **deja de bajar tu disponible**; cuando pagues el estado, ese monto es plata
  nueva que sale y baja el disponible del mes en que pagas. Lo que sí pagaste antes del cierre sigue contando como gastado.
- **Aviso:** el Dashboard avisa («Paga $X antes del dd/mm») desde 3 días antes del cierre, y el pago aparece en «Próximos
  vencimientos» con fecha el día anterior al cierre.
- **Compras en cuotas: solo informativas.** Al registrarlas con «+ Gasto» indicas el N.º de cuotas y el valor de cada una. Quedan
  en una sección aparte de la pestaña, con los meses en que se factura cada cuota: la 1.ª cuota cae en el primer cierre igual o
  posterior a la fecha de compra (si compras después del cierre, parte el mes siguiente). **No** cuentan como «por pagar», no
  mueven el cupo y no bajan el disponible; pesan recién cuando pagas la tarjeta (el pago de lo facturado: lo que cubre lo contado
  ya estaba descontado y el resto, p. ej. las cuotas, baja el disponible de ese mes).
- **Quitado a propósito:** tasas, CAE, rotativo, pago mínimo, estados de cuenta, periodos a mano, avances, regularización y
  «Costos financieros». Las columnas antiguas siguen en la base de datos pero no se usan.

## Reglas de negocio implementadas

- **Disponible real del mes** = ingresos (recibidos + esperados) − gastado hasta hoy − comprometido pendiente − ahorro planificado − lo enviado desde la cuenta principal a otras cuentas en el mes (neto de lo que vuelve; sin contar la transferencia del ahorro del mes, que ya va en «ahorro planificado»). Una transferencia sigue sin ser gasto ni ingreso, pero ese dinero ya salió de la cuenta.
- **Disponible por día** = disponible real ÷ días desde hoy (inclusive) hasta el día anterior al próximo ingreso (mínimo 1).
  Si hoy es el día de ingreso, el próximo es el del mes siguiente; si el mes es más corto que el día configurado (30 en
  febrero) se usa su último día. Un disponible negativo se divide truncando hacia cero.
- **Ingresos esperados:** un ingreso recurrente cuenta como esperado hasta que lo marcas como recibido.
  Puede llegar un **día fijo** o el **último día hábil del mes** (lunes a viernes; los feriados no se consideran). Si el monto
  varía, escribe uno aproximado: el botón «recibido» del Dashboard está activo siempre y deja corregir el monto real.
- **Gasto fijo:** se genera «pendiente» al iniciar el mes; al pagarlo se crea el gasto real y se muestra la diferencia.
  «Deshacer» o borrar ese movimiento lo deja pendiente otra vez.
- **Transferencias** no son gasto ni ingreso. **Créditos:** la cuota completa es gasto (categorías «Crédito hipotecario» y
  «Crédito de consumo»); cuotas en UF se estiman con el valor de la UF que escribas en *Parámetros*.
- **Tarjetas: lo comprado no es dinero que salió.** Cada peso se cuenta una sola vez:
  - **«Gastado hasta hoy» es solo dinero que ya salió de tus cuentas.** Una compra con tarjeta no lo sube: queda como
    **«por pagar con tarjeta»**, dentro de lo comprometido, y **baja tu disponible de inmediato** (así no gastas dos veces
    lo que ya debes). La compra al contado y la 1.ª cuota cuentan en el mes de la compra; las cuotas 2, 3… en el mes en
    que se facturan.
  - **Al pagar la tarjeta, ese monto pasa de «por pagar» a «gastado» y el disponible no cambia.** El pago nunca es un gasto
    nuevo. Cada pago cubre solo lo que **ya habías registrado cuando pagaste** (un pago hecho antes de una compra no la cubre), lo más antiguo primero: si cubren compras de meses anteriores
    (ya descontadas entonces) no cambian nada este mes. **Lo que sobra** (por ejemplo, la deuda que ya tenías antes de usar la
    app, o intereses que no anotaste) es plata nueva que sale y sí baja el disponible. Al registrar un pago, la app te avisa
    a cuál de estos casos corresponde.
  - La torta por categoría sigue mostrando **en qué gastas** (las compras con tarjeta por su categoría), por lo que su total
    puede diferir de «Gastado hasta hoy».
  - Un **avance no es gasto ni ingreso**: el dinero entra a una cuenta y sus cuotas son «por pagar» en el mes en que se facturan.
- **Eliminar:** si el registro (cuenta, categoría, tarjeta, crédito, ingreso recurrente) tiene historial, se **archiva**
  (conserva el historial, desaparece de listas y totales, se puede reactivar); si no, se borra. Una cuenta con saldo no se
  elimina y siempre existe exactamente una cuenta principal. Una compra con tarjeta se elimina completa, con todas sus cuotas.
- Al **editar una cuenta**, el monto que escribes es el **saldo actual**; la app ajusta el saldo inicial para que cuadre.

## Decisiones (revisables)

- Mes **calendario** para ingresos, gastos y comprometido; lo que sobra de un mes **no** se arrastra al siguiente.
- Un **gasto no puede tener fecha futura** (los pagos futuros van en gastos programados).
- **Comprar con tarjeta baja el disponible al comprar, pero no sube «Gastado»** (opción B, elegida por el usuario): el dinero
  no ha salido, así que se muestra como «por pagar con tarjeta» y pasa a «gastado» cuando pagas la tarjeta.
- **Variables recurrentes:** el promedio redondea al peso más cercano y solo considera meses pagados anteriores al mes que
  se estima. El presupuesto es por mes calendario y no se arrastra; «Copiar mes anterior» no pisa los montos ya definidos.
- Los movimientos de tarjeta **no se editan**: se borran y se vuelven a registrar (así sus cuotas y periodos no se desfasan).
- El valor de la cuota de una compra es el precio dividido en partes iguales, salvo que lo corrijas; no se calculan intereses.
- Modelos agregados a los 10 del `CLAUDE.md`: `Credito`, `IngresoProgramado`, `Configuracion` y el tipo de movimiento `avance`;
  `PresupuestoMensual` (Fase 2) y el parámetro `ventana_promedio`; `Movimiento` tiene además `cuenta_destino_id`, `compra_tarjeta_id` y `estado_cuenta_id`. `EstadoCuentaTarjeta` quedó sin uso
  (los periodos se calculan desde el día de cierre).
- Montos siempre enteros (CLP). La UF se guarda en diezmilésimas y su valor en centésimas de peso.
- Sin protección CSRF ni login: pensada para uso personal en `localhost`.

## Estructura

```
app/
  __init__.py          factory de Flask, filtros y contexto común
  models.py            modelos SQLAlchemy
  migraciones.py       agrega columnas nuevas a bases antiguas (sin borrar datos)
  reloj.py             fecha de «hoy» (configurable para pruebas)
  routes/              dashboard, movimientos, programados, tarjetas, presupuesto, configuracion
  services/            cálculos y lógica (sin Flask): disponible, fechas, uf, saldos, programados, consultas,
                       tarjetas_calculo y presupuesto_calculo (puros), tarjetas y presupuesto (con base de datos)
  templates/  static/  Jinja2, CSS propio, JavaScript vanilla y Chart.js 4.4.4 (copia local)
tests/                 pytest: cálculo del disponible, tarjetas, programados, cuentas, validaciones, rutas, migración
seed.py  run.py  requirements.txt
```

Los cálculos financieros viven solo en `app/services/` (`disponible.py`, `fechas.py` y `tarjetas_calculo.py` son funciones puras).

## Paleta de color («Pizarra») y cómo cambiarla
Todos los colores de la interfaz viven en **un solo archivo: `app/static/css/tokens.css`** (la misma paleta del Hub Zulueta). Cada token es un par `light-dark(claro, oscuro)` y el tema lo decide `data-tema` (`auto` sigue al sistema, `claro`, `oscuro`; el interruptor ◐ lo guarda en el navegador y se aplica antes de pintar, sin parpadeo).
- **Para cambiar de paleta** edita solo los valores de la sección «PALETA» de `tokens.css`. Ni `styles.css`, ni las plantillas ni el JS propio escriben colores: usan `var(--token)`.
- Los gráficos (Chart.js) leen los tokens con `window.colorDe('--token')` (`static/js/colores.js`), que los resuelve para el tema activo.
- Excepción: el color de cada categoría se guarda en la base de datos y se muestra tal cual.
- La prueba `tests/test_paleta.py` falla si aparece un hex, `rgb()`/`hsl()` o un color con nombre fuera de `tokens.css`.

## Dashboard (maqueta B)
Panel izquierdo fijo con el resumen (disponible real, disponible por día, semáforo, ingresos, gastado, comprometido, ahorro planificado, saldo en banco y «+ Gasto») y, a la derecha, el detalle: alertas, gasto acumulado (este mes vs mes anterior vs ritmo ideal), gastos por categoría, top 5 gastos, próximos vencimientos y lo demás del mes. En el teléfono todo va en una sola columna y el menú se abre con ☰. Los datos nuevos salen de `app/services/resumen_dashboard.py` (solo lectura; no cambia reglas de negocio). La pantalla «Reportes» es un acceso en el menú; sus cálculos llegan en la Fase 4.

## Instalar como app (PWA)
La app es instalable desde el navegador: en Chrome/Edge (Windows y Android) usa «Instalar app» o «Agregar a la pantalla de inicio»; en iPhone, Compartir → «Agregar a inicio». Piezas (blueprint `pwa`, sin contraseña porque el navegador las pide antes de iniciar sesión y no llevan datos): `/manifest.webmanifest`, `/sw.js` y `/sin-conexion`.
- El **service worker nunca guarda páginas ni datos financieros**: para `/static/` usa red primero (con copia de respaldo), las navegaciones van siempre a la red y, si falla, muestra `/sin-conexion` con un botón «Reintentar». Si cambias esa página, sube `VERSION_SW` en `app/routes/pwa.py`.
- Los colores del manifiesto (`theme_color` y `background_color`) son hex porque es JSON, no CSS: son los valores claros de `--riel` y `--fondo` de `tokens.css` (una prueba verifica que coincidan). Es el único caso con hex fuera de `tokens.css`.
- **Cambiar el ícono:** edita `app/static/img/icono.svg` (conserva los ids `fondo` y `glifo`) y ejecuta `python scripts/generar_iconos.py` (necesita Playwright y Chrome); regenera `icono-192.png`, `icono-512.png`, `icono-maskable-512.png` y `apple-touch-icon.png`. El ícono actual es el medidor del mes (idea B de las maquetas `fin-icono-*`, elegida por el usuario). Tras cambiarlo hay que regenerar también `escritorio/finanzas.ico` (`escritorio/hacer_icono.py`) y recompilar el instalador.

## Instalar en Windows (.exe)
Una ventana de escritorio (pywebview / WebView2) que abre la app publicada. Todo vive en `escritorio/`; sus dependencias están en `escritorio/requirements-escritorio.txt` (NO en el `requirements.txt` de la app, que instala Vercel).
- **Compilar:** `powershell -File escritorio\build.ps1` (crea `escritorio\.venv`, regenera el ícono, empaqueta con PyInstaller y compila con Inno Setup 6). Deja `dist\ControlFinanzas-Setup-<versión>.exe`. La versión está en `escritorio/version.txt`. `-SinInstalador` deja solo la carpeta ejecutable; `-Prueba` compila la variante de prueba.
- **Instalar:** ejecuta el `.exe` (por usuario, sin administrador; se instala en `%LOCALAPPDATA%\Programs\ControlFinanzas`, con acceso en Inicio y, si quieres, en el Escritorio). Para actualizar, ejecuta el instalador nuevo encima. Desinstalar no borra datos (la app no guarda datos financieros en el equipo; solo el perfil de la ventana en `%LOCALAPPDATA%\ControlFinanzas`, que mantiene la sesión de 90 días).
- **SmartScreen:** como el instalador no está firmado, Windows puede avisar «Windows protegió su PC / editor desconocido»: pulsa **Más información → Ejecutar de todas formas**.
- **Cambiar la dirección:** variable de entorno `FINANZAS_URL`, o un archivo `escritorio.json` junto a `ControlFinanzas.exe` con `{"url": "https://mi-direccion"}`. Por defecto abre `https://control-finanzas-dc.vercel.app`.
- **Cambiar el ícono:** edita `app/static/img/icono.svg` y vuelve a ejecutar `build.ps1` (genera los PNG de la PWA y `escritorio/finanzas.ico`).
- **Verificar sin tocar tu instalación:** `escritorio\build.ps1 -Prueba` y luego `escritorio\verificar_instalador.ps1`: instala la variante de prueba (otro AppId y carpeta) en una carpeta temporal, abre la app contra un servidor local, comprueba ventana, ausencia de consola e instancia única, y desinstala.
- **0.1.1 (corrección):** la ventana se congelaba al ingresar y costaba cerrarla. Causa: el objeto que se ofrece a la página (`Api`) guardaba la ventana como atributo público y pywebview lo recorría hasta el infinito sobre los objetos nativos de WebView2 en cada carga. Ahora los datos internos llevan `_`, ya no se usa `evaluate_js` al cargar (los enlaces externos los maneja un script en `base.html`), el tamaño se guarda con el evento `resized` y el cierre tiene un tope de 5 s. `escritorio.log` registra inicio, carga, cierre y duración, con hora.
- Sin conexión, la ventana muestra una página local «Sin conexión» con botón «Reintentar»; los enlaces a otros sitios se abren en el navegador.
