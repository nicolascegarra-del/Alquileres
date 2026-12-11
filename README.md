# Kobro (by KLYP)

> Antes se llamaba «Kobro». El dominio sigue siendo `alquileres.klyp.es` hasta que se decida otro.


PWA para que propietarios lleven la cuenta de sus alquileres desde el móvil: pagos, impagos por inmueble, facturas de suministros y contacto de cada inquilino.

## Qué incluye

| Dirección | Qué es |
|---|---|
| `/` | Landing con acceso y planes |
| `/app` | La app del propietario (PWA instalable) |
| `/admin` | Panel de administración: usuarios, sus inmuebles, plan y límites, facturas de suministros por usuario y correo SMTP |
| `/healthz` | Comprobación de que el servidor responde |

- **Servidor:** `server.py`, Python 3 sin dependencias externas (no hay `pip install`).
- **Datos:** SQLite en `DATA_DIR/klyp.db`; PDF de las facturas de suministros en `DATA_DIR/uploads`. Todo lo que hay que conservar está en esa carpeta.
- **Registro:** nombre, correo, móvil y clave. La cuenta queda pendiente hasta que el usuario pulsa el enlace del correo de activación (vale 48 horas). Hace falta tener configurado el correo (SMTP) en `/admin`; sin él, el registro avisa de que no se pueden crear cuentas.
- **Acceso:** correo o móvil, y clave. La sesión queda abierta un año en el dispositivo.
- **Planes:** Gratis, Básico y Pro, con máximo de inmuebles y de personas invitadas. Los nombres, precios y límites se cambian en `/admin`. El plan de cada usuario lo asigna el administrador a mano: **no hay cobro automático**.

## Inquilinos, IPC y facturas de suministros

- **Inquilinos por fechas:** cada inmueble guarda una lista de contratos (inquilino, teléfono, renta, fecha de inicio y de fin). Con «Cambiar de inquilino» el anterior queda cerrado la víspera y conserva sus pagos y deudas. Las fechas de dos inquilinos no pueden pisarse. Si uno sale y otro entra dentro del mismo mes, la renta de ese mes se reparte por días (por ejemplo, sale el 15 de mayo: paga 15/31 de la renta; el nuevo paga los 16 días restantes y su día de cobro ese mes es el día que entra). En la ficha, «Corregir el importe de un mes» permite poner otra cantidad a mano.
- **Subida del IPC:** se apunta el porcentaje y la fecha desde la que aplica (al dar de alta el inmueble o después, en la ficha). La renta sube sola desde la mensualidad de ese mes; los meses anteriores no cambian. Pasada la fecha, la ficha vuelve a mostrar «Sin subida de IPC programada» para apuntar la del año siguiente.
- **Facturas de suministros** (pestaña Suministros): solo en los inmuebles con la casilla «Necesito facturas de suministros». Se sube el PDF o se hacen fotos al papel, una por página; las fotos se convierten en un PDF en el propio móvil (máximo 5 MB) con tipo (luz, agua u otro con texto libre), importe y fecha. La factura se asigna al inquilino que estaba en el inmueble en esa fecha y queda **pendiente de cobro** hasta que se pulsa «Cobrar»: igual que en el alquiler, se elige la fecha (hoy u otra) y si se ha cobrado en efectivo o por banco. Cuenta en Pendiente; Inicio, el informe anual y el resumen de Impuestos muestran la forma de cobro.
- **Subida en dos pasos:** 1) el documento (PDF o fotos); 2) los datos, con la factura a la vista (al lado en el ordenador, desplegable en el móvil; se muestra con PDF.js, incluido en `public/vendor/pdfjs`) y un botón **Atrás** que conserva lo escrito.
- **Lectura con IA (opcional):** si el administrador la configura en `/admin` → «IA para leer facturas», al pasar al paso 2 la IA lee el PDF y rellena tipo, importe, fecha e inmueble (por la dirección de suministro). El usuario revisa y corrige antes de guardar. Si la IA falla, se rellena a mano.
- **Envío por WhatsApp o correo:** tras guardar, «WhatsApp» y «Correo» abren el mensaje ya escrito, con un enlace al PDF, para el teléfono o el correo del inquilino; solo hay que pulsar Enviar. «Enviar el PDF como archivo» usa el menú de compartir del móvil para adjuntar el documento de verdad. No es un envío sin intervención: eso exige la API de WhatsApp Business de Meta o un servidor de correo.
- **Correo automático (SMTP):** si el administrador configura en `/admin` el servidor de correo, al guardar una factura se envía sola al correo del inquilino con el PDF adjunto (hay una casilla, marcada por defecto, para no enviarla). En la lista, «Correo» la envía o reenvía directamente; si falla, la factura queda marcada con «Correo no enviado» y el motivo. Sin SMTP configurado, «Correo» abre el correo del móvil con el mensaje escrito.
- **Seguimiento por inmueble:** en Facturas se puede filtrar por inmueble y ver lo pendiente, lo facturado en el año por tipo y lo cobrado. La ficha del inmueble muestra el mismo resumen.
- **Enlace del PDF:** `/factura/<clave>.pdf` se abre sin iniciar sesión, para que el inquilino pueda verlo. La clave es aleatoria (128 bits); quien tenga el enlace puede ver esa factura.

## Pantallas y cobros

- **Pestañas (5, con letra grande):** Inicio · Pendiente · Suministros · Inmuebles · **Más**. Impuestos se abre desde «Más».
- **Inicio:** **este mes**, **3 meses** o **este año**. Una sola tarjeta: «Este mes ha cobrado X € de Y € previstos» con la barra de progreso y el botón rojo **«Le deben … · Ver quién ›»** (lleva a Pendiente; es la misma cifra que allí) o «Nadie le debe nada». **«Ver el detalle»** despliega alquileres (previsto, cobrado, efectivo, banco, ya vencido, aún no toca, cuotas de acuerdos) y suministros. Abajo, el **informe anual en PDF** y, si no tiene la app instalada, el aviso para instalarla.
- **Importes:** siempre con punto de miles y coma decimal (1.630 €, 42,35 €); el «€» nunca se separa de la cifra. En los campos se escribe con coma (también se acepta punto).
- **Informe anual en PDF** (año actual o anterior): indicadores (previsto, cobrado, pendiente, tasa de cobro, suministros, deuda total, ocupación), gráfico de barras mes a mes, cómo se ha cobrado (banco, efectivo), resumen económico del año, facturas emitidas y una tabla por inmueble. No incluye gastos del propietario porque la app no los registra.
- **Cobrar:** se elige el importe (puede ser **parcial**: lo que falta queda pendiente), la fecha (**hoy** u otra) y la forma (**efectivo** o **banco**). Un mes puede tener varios cobros; en la ficha del inmueble se ven todos y se pueden quitar.
- **Pendiente** muestra cada mes desde el mismo día de cobro (si paga el día 1, ese día ya aparece para anotarle el cobro).
- **Subida del IPC:** propone como fecha el próximo aniversario del contrato, enseña el último IPC publicado por el INE (el mismo que usa la calculadora) con el botón «Usar este porcentaje», y calcula al momento la renta nueva antes de guardar.
- **Ha pagado todo** (en Pendiente, cuando debe más de una cosa): enseña la lista y el total, se elige fecha y forma de pago y se anotan de una vez todos los meses y facturas de suministros que debe. Los acuerdos de pago no se incluyen.
- **Contactar** (desde Pendiente o desde la ficha): teléfono, WhatsApp y correo con el mensaje de recordatorio, y el detalle de lo que debe.
- **Ficha del inmueble** (desde Inmuebles): inquilinos, cambio de inquilino, **Finalizar contrato** (con la fecha del último día; lo que deba se conserva), **Asignar un inquilino** si no tiene, IPC, historial de cobros mes a mes (se ven los 2 últimos meses y los que tienen algo pendiente; el resto con «Ver meses anteriores»), acuerdos, facturas y datos del inmueble.
- **Añadir un inmueble** va en pasos: 1) el inmueble (nombre y dirección); 2) el inquilino (nombre, teléfono, renta, día de pago y fecha de inicio) y **Guardar**; 3) opcional, «Añadir más datos»: facturas de suministros, correo, fecha de fin, impuestos y subida del IPC. Al cambiar o dar de alta un inquilino, lo opcional va plegado en «Más datos».
- **Facturas de suministros:** cada una tiene **Enviar al inquilino** (abre WhatsApp, Correo o el PDF como archivo) y **Ha pagado**; «Ver el PDF» y «Borrar la factura» van como enlaces pequeños.
- **Más:** lista corta (Impuestos, Mi plan, Personas que me ayudan, Tamaño del texto, Datos para las facturas, Cambiar mi clave, Tener la app en el móvil) y cada opción abre su pantalla. Abajo, Cerrar sesión, Borrar mi cuenta y la política de privacidad.
- **Con el texto «Grande» o «Muy grande»**, los botones que van de dos en dos se ponen uno debajo de otro.
- **Tamaño del texto:** botones A− / A+ arriba, o en Más → Tamaño del texto (Pequeño, Normal, Grande, Muy grande). Se guarda en la cuenta del usuario.
- Los cobros de versiones anteriores pasan solos al nuevo sistema, con la forma de pago sin indicar.

## Alta de un inquilino con fecha pasada

Si el contrato empieza antes del mes actual, al darlo de alta la app pregunta qué hacer con los meses ya vencidos:
- **Generarlos como pendientes de cobro** (aparecen en Pendiente).
- **Generarlos como ya cobrados** (para un inquilino que está al día; se anotan como cobrados el día de cobro de cada mes, sin forma de pago).
- **No generarlos** (se empieza a contar desde este mes).

## Impuestos

Activada para todos los propietarios; el superadmin puede quitársela a un usuario en `/admin` (columna «Impuestos»). Muestra, por año y trimestre, las facturas de alquiler emitidas (base, IVA, retenciones, total) y las de suministros, y permite **descargar un ZIP para el asesor**:
- `Alquiler (ventas)/` con los PDF de las facturas de alquiler y `Alquiler (ventas).csv` con el resumen y los totales.
- `Suministros/<inmueble>/` con los PDF de las facturas de suministros y `Suministros.csv`.
- Los CSV usan `;` y coma decimal, y se abren directamente con Excel.

## IVA, retención de IRPF y facturas de alquiler

- **En el inquilino** (apartado «Impuestos y factura»): IVA (sin IVA, 21 % o 10 %), retención de IRPF (sin retención o 19 %), NIF y dirección fiscal del inquilino, y si la factura se hace y envía **automáticamente** cada mes, con el día.
- **Lo que se cobra** cada mes es base + IVA − retención (por ejemplo 1.000 + 210 − 190 = 1.020 €). La ficha y la pantalla de cobro muestran el desglose. El reparto por días se aplica a la base.
- **Datos fiscales del propietario** en Cuenta → «Datos para las facturas»: nombre o razón social, NIF, calle, número, código postal, población, municipio, provincia, teléfono, correo, número de cuenta (IBAN, se comprueba el dígito de control) y serie. El IBAN aparece en la factura como forma de pago. Sin ellos no se emiten facturas.
- **Emitir:** en la ficha del inmueble, cada mes tiene «Emitir factura» (si el inquilino tiene NIF o impuestos). La factura es un PDF con los datos de las dos partes, el periodo, la base, el IVA, la retención y el total; en vivienda sin IVA lleva la mención de exención. Se puede ver y enviar por correo.
- **Numeración** correlativa por propietario, serie y año: `2027-A-0001`, `2027-A-0002`… Un mes no se factura dos veces. Solo se puede borrar la **última** emitida (para corregir un error sin dejar huecos).
- **Automático:** el servidor revisa cada hora los contratos con factura automática; cuando llega el día del mes, emite la factura de ese mes y la envía al correo del inquilino. Si el servidor estuvo apagado ese día, la emite en cuanto arranca. Los fallos de envío quedan anotados en la factura.
- **Importante (VERI\*FACTU):** la normativa española de sistemas de facturación (Reglamento VERI\*FACTU) puede exigir a los programas que emiten facturas requisitos que esta app **no** cumple: registro encadenado, código QR y envío a la AEAT. Consulte con su asesor antes de usar estas facturas con inquilinos reales.

## Pendiente y acuerdos de pago

- **Pendiente por persona:** la pestaña agrupa las deudas por inquilino, no por casa. Si en una casa un inquilino debe y el siguiente no, solo aparece el que debe, aunque ya no viva allí.
- **Acuerdo de pago:** con un inquilino que debe meses anteriores o facturas, «Hacer un acuerdo de pago» recoge esa deuda (se puede cambiar la cantidad) y pide cuánto pagará al mes en total. Lo que pase de la renta va a la deuda: debe 3.000 €, paga 400 € de renta y acuerdan 600 € al mes, así que van 200 € a la deuda durante 15 meses. Si el inquilino ya no vive allí, todo lo que pague va a la deuda.
- La renta del mes en curso no entra en el acuerdo: se sigue cobrando aparte, como cualquier mes.
- Los meses y facturas incluidos dejan de salir sueltos y pasan a «En acuerdo de pago». Los pagos del acuerdo se anotan en la pantalla del acuerdo; la app avisa si va retrasado en las cuotas, y se puede marcar como no cumplido (la deuda que queda sigue en Pendiente). Cuando se paga entero, esos meses y facturas pasan a «Pagado con el acuerdo».
- «Enviar el acuerdo por WhatsApp» manda al inquilino las condiciones por escrito.

## Administración de usuarios

`/admin` tiene un menú arriba con cinco apartados (se recuerda en la dirección, por ejemplo `/admin#planes`):
- **Usuarios:** resumen, «+ Dar de alta un propietario» (se despliega al pulsar), buscador y lista de usuarios. La explicación de las columnas está en «¿Qué significa cada columna?».
- **Planes:** planes y límites.
- **Correo y mensajes:** servidor de correo (SMTP) y textos de los mensajes (cada uno plegado: se abre al pulsar su nombre).
- **Web:** correos captados con la plantilla de Excel e IPC de la calculadora.
- **Ajustes:** IA para leer facturas y correo de contacto.

En el móvil, las tablas se ven como tarjetas (una por usuario o por plan), sin desplazarse hacia los lados.

En `/admin`, la tabla de usuarios muestra de cada uno: alta, último acceso, inmuebles dados de alta frente a su máximo, ayudantes, plan, si tiene activadas las facturas de suministros y los demás apartados.

- **Ver** (columna Inmuebles) muestra sus inmuebles: nombre, dirección, inquilino actual y si usa facturas.
- **Límite de inmuebles:** cada plan tiene su máximo (se cambia en «Planes y límites»). Además, a un usuario concreto se le puede poner un límite propio desde «Ver», que manda sobre el del plan. Bajar el límite no borra inmuebles: solo impide añadir más.
- **Facturas de suministros:** «Desactivar» quita a ese usuario la pestaña Facturas y la casilla «Necesito facturas de suministros». Sus facturas no se borran y vuelven a verse si se activa otra vez.

## Planes y «Mejore su plan»

| | Gratis | Básico | Pro |
|---|---|---|---|
| Precio | 0 € | 3,99 €/mes o 39 €/año | 7,99 €/mes o 79 €/año |
| Inmuebles | 1 | 5 | Sin límite |
| Personas que ayudan | 1 | 3 | 10 |
| Cobros, retrasos, acuerdos, WhatsApp, IPC | Sí | Sí | Sí |
| Facturas de suministros y lectura con IA | No | Sí | Sí |
| Impuestos, informe anual y ZIP | No | Sí | Sí |
| Facturas de alquiler | No | No | Sí |

- Estos valores se pusieron una sola vez al actualizar. Después se cambian en `/admin` → «Planes y límites» (nombre, precio al mes y al año, límites y qué incluye cada plan).
- **Prueba gratis:** quien se registra (o a quien da de alta el superadmin) prueba 30 días el plan «Básico». Después vuelve a su plan sin perder nada. La última semana ve en Inicio un aviso con los días que le quedan. En `/admin` aparece «Prueba hasta…».
- **Al llegar a un límite** (añadir un inmueble o una persona de más, subir una factura de suministros, abrir Impuestos, descargar el informe anual o emitir una factura de alquiler) se abre la pantalla **«Mejore su plan»**: explica qué incluye cada plan, recomienda el más barato que sirve y tiene el botón «Quiero el plan…». El servidor también lo comprueba.
- **Nunca se borra nada:** si un usuario baja de plan, sigue viendo y cobrando lo que tenía; solo no puede crear cosas nuevas que su plan no incluye. Las facturas automáticas de alquiler se dejan de emitir sin el plan Pro.
- **Mientras no haya pago en línea:** «Quiero el plan…» deja una petición. En `/admin` el usuario aparece con «Pide Básico (fecha)». Póngase en contacto con él y cámbiele el plan en el desplegable; la petición desaparece sola.
- Los **administradores** no tienen límites.

## Añadir personas y dar de alta propietarios

- **El propietario**, en Cuenta → **Añadir una persona**: nombre, correo y qué puede ver o anotar en cada apartado. Le llega un correo con un enlace (vale 7 días) para **crear su contraseña** y entrar; si ya tenía cuenta con ese correo, solo tiene que entrar con su clave para aceptar. No hay códigos. Desde la lista se puede reenviar o anular la invitación y cambiar los permisos.
- **El superadmin**, en `/admin` → **Dar de alta un propietario**: nombre, correo y plan. Le llega un correo para crear su contraseña. Hasta entonces aparece como «Sin contraseña todavía», con el botón «Reenviar correo».

## Borrar datos de un usuario (superadmin)

En `/admin`, botón **Ver** del usuario → **Borrar datos**:
- **Empezar de cero:** borra cobros, acuerdos de pago, facturas de suministros (con sus PDF) e importes corregidos. **Se conservan los inmuebles y los inquilinos** (con sus rentas e IPC).
- **Borrar todo:** además borra los inmuebles y los inquilinos.
- **Contar desde:** fecha a partir de la cual cuentan los meses (por ejemplo, 1/1/2027). Los meses anteriores no aparecen ni cuentan como deuda.
- La cuenta, el plan y las personas que le ayudan se mantienen. Para confirmar hay que escribir el correo del usuario. **No se puede deshacer**: haga antes una copia del volumen `/data`.

## Gestorías y administradores de fincas (cuenta Profesional)

- **Alta:** se registran solas en `/app?registro=gestoria` (o desde `/profesionales` y la portada; la antigua `/gestorias` redirige allí): nombre de la gestoría, persona de contacto, correo, móvil y clave, y aceptan las **condiciones para profesionales** (`/condiciones-profesionales`, con el encargo del tratamiento). Reciben el correo de activación como cualquier usuario.
- **Prueba:** 30 días con todo. El día 31 la cuenta **se pausa** (no se borra nada): al entrar ven «Cuenta en pausa… hable con el administrador de la app: correo». El correo se pone en `/admin` → «Correo de contacto» (si está vacío, se usa `PRIVACY_EMAIL`).
- **En `/admin`** cada gestoría aparece con su nombre, número de clientes y estado («Prueba hasta…», «En pausa» o «Activa (paga)»), con los botones **Marcar como pagada** / **Quitar pago** y **+15 días de prueba**. El plan (Profesional o Profesional+) se cambia en el desplegable. Los clientes de una gestoría aparecen como «Cliente de…».
- **Planes Profesional:** Profesional (29 €/mes o 290 €/año, hasta 50 inmuebles) y Profesional+ (59 €/mes o 590 €/año, hasta 150). El límite es la **suma de inmuebles de todos sus clientes**. Se editan en «Planes y límites» (marcados «Gestorías»). Los propietarios no los ven.
- **Pantalla «Mis clientes»:** al entrar, la gestoría ve la lista de sus clientes con sus inmuebles y lo que les deben (primero los que tienen deudas), el total y un buscador. Al pulsar un cliente entra en sus alquileres con las pantallas de siempre y una barra arriba «Cliente: … · ‹ Mis clientes».
- **Añadir un cliente:** nombre y acceso:
  - **No entra en la app:** la gestoría lo lleva todo; no hace falta correo.
  - **Puede ver sus alquileres:** le llega un correo para crear su clave; ve cobros, lo pendiente e informes, sin cambiar nada.
  - **Puede ver y anotar:** igual, pero puede anotar y cambiar datos.
- **El plan de la gestoría cubre a sus clientes** con todas las funciones («Incluido con Gestoría…»). Si la gestoría está en pausa, sus clientes siguen con su propio plan (Gratis) sin perder nada.
- **Gestionar un cliente:** cambiar el acceso (si se le quita, deja de poder entrar al momento), reenviar el correo, **dejar de llevarlo** (conserva su cuenta y sus datos, con 30 días del plan Básico; si no tenía correo, hay que ponerlo para que pueda crear su clave) o **borrarlo** (solo si no entra con su propia clave; hay que escribir su nombre).
- Una gestoría no puede borrar su cuenta mientras tenga clientes que no entran en la app.
- Textos de correo nuevos (editables en `/admin`): «Cliente dado de alta por una gestoría» y «La gestoría deja de llevar a un cliente».
- **Mi equipo (Más → Mi equipo):** el titular de la gestoría da de alta a las personas de su despacho (nombre y correo). Les llega un correo para crear su clave. Cada una entra con su propia clave y solo puede hacer lo que el titular marque: dar de alta y gestionar clientes, inmuebles e inquilinos, facturas de suministros, cobros e informes, acuerdos de pago y reclamar los pagos. «Cambiar permisos» y «Quitar» (borra la cuenta de esa persona, no los datos de los clientes). El número máximo de personas es el de «Personas que ayudan» del plan. Si la gestoría se pausa o se borra, sus empleados tampoco pueden entrar.
- **Logo de la gestoría (Más → Logo de la gestoría):** se sube una imagen (el móvil la reduce sola). Sale en el informe anual de sus clientes («Preparado por…») y en las facturas de alquiler («Gestionado por…»). Los mensajes a los inquilinos llevan el nombre de la gestoría al final.
- **Descargar todo de una vez:** al final de «Mis clientes», se elige el año y el periodo y se descarga un ZIP con una carpeta por cliente (informe anual en PDF y facturas). El buscador limita la descarga a los clientes buscados. Lo pueden usar el titular y los empleados con permiso de «Cobros e informes».
- **Pago automático del plan Profesional:** pendiente de la pasarela de pago (Stripe). Hoy se marca a mano en `/admin` con «Marcar como pagada».

## Usuarios autorizados y permisos

- **Usuario autorizado:** la persona que entra por una invitación. Trabaja en los alquileres de quien le invitó y **no tiene alquileres propios**; para tenerlos necesita una suscripción, y el superadmin lo cambia en `/admin` con «Pasar a propietario».
- Las cuentas que ya existían y ayudan a alguien sin tener inmuebles propios cuentan como autorizadas. Las que tienen inmuebles propios siguen siendo de propietario (conservan sus alquileres y además ven los de quien les invitó).
- **Permisos** (el propietario los marca al invitar y los cambia en Cuenta → «Cambiar permisos»). El autorizado **solo ve los apartados de sus permisos** y solo puede hacer lo que permiten:
  - **Añadir inmuebles:** alta de inmuebles y gestión de inmuebles e inquilinos (cambios, cambio de inquilino, IPC, finalizar contrato, quitar).
  - **Añadir facturas de suministros:** pestaña Suministros; subirlas, enviarlas y marcarlas como cobradas.
  - **Gestionar cobros:** pestañas Inicio, Pendiente, Suministros e Impuestos; anotar y quitar cobros de alquileres **y de suministros**, enviar las facturas de suministros al inquilino, corregir importes y emitir facturas de alquiler. No puede subir ni borrar facturas de suministros.
  - **Gestionar acuerdos de pago:** pestañas Inicio y Pendiente; hacer acuerdos y anotar sus cuotas.
  - **Contactar para reclamar los pagos:** pestañas Inicio y Pendiente; botón Contactar (llamada, WhatsApp, correo) y envío del acuerdo por WhatsApp.
  - La pestaña Inmuebles solo aparece con «Añadir inmuebles». Sin ningún permiso, el autorizado solo ve Cuenta.
- Los invitados anteriores a este cambio conservan sus permisos traducidos: «ver y anotar» en Pagos → cobros, acuerdos y contactar; en Suministros → añadir facturas; en Inmuebles → añadir inmuebles. Los permisos antiguos no se borran de la base de datos; los nuevos se guardan aparte en cuanto se cambian.
- **El administrador**, en `/admin`, puede además quitar apartados enteros a cualquier usuario.

El servidor comprueba los permisos en cada petición; no basta con ocultar la pestaña.

## Activación de cuentas

- Al registrarse se envía un correo con el enlace `https://alquileres.klyp.es/app?activar=…`. Al pulsarlo, la cuenta se activa y el usuario entra directamente.
- Si intenta entrar sin haberla activado, la app se lo dice y le ofrece **Enviarme otra vez el correo** (como mucho 5 veces cada 15 minutos). Cada correo nuevo anula el enlace anterior.
- Si alguien se registra y nunca activa la cuenta, puede volver a registrarse con el mismo correo o móvil: la cuenta pendiente se sustituye.
- Si un usuario viene de una invitación, la invitación se acepta al activar la cuenta.
- En `/admin`, las cuentas pendientes aparecen como **Sin activar**, con los botones **Activar** (sin correo, por ejemplo si no le llega) y **Reenviar correo**.
- Las cuentas que ya existían antes de este cambio, y las de administrador creadas con `crear-admin`, quedan activadas.

## Si un usuario olvida su clave

1. En la app pulsa **«He olvidado mi clave»**, escribe su correo o su móvil y pulsa **«Enviarme el enlace»**.
2. Le llega un correo (texto editable en `/admin` → Correo y mensajes → «Recuperar la clave») con un enlace que **vale 1 hora y un solo uso**.
3. Al abrirlo elige una clave nueva y entra directamente. Se cierran las sesiones abiertas en otros dispositivos.

- La respuesta es la misma exista o no la cuenta (no se revela quién está registrado). Como mucho 5 peticiones cada 15 minutos por correo y por conexión.
- **Si no tiene correo o no le llega:** sigue existiendo el código de recuperación. En `/admin` pulse **Código de recuperación** en su fila (vale 24 horas, un solo uso), dígaselo, y él lo escribe en «¿Le ha dado Kobro un código de recuperación?». Compruebe antes que quien lo pide es el titular.

## Variables de entorno

| Variable | Para qué | Valor en Docker |
|---|---|---|
| `PUBLIC_URL` | Dirección pública de la app. Se usa en los enlaces de facturas e invitaciones que se envían por WhatsApp o correo. | `https://alquileres.klyp.es` |
| `ADMIN_PHONE` | Opcional. Móvil (o móviles separados por comas) de quien administra. La cuenta registrada con ese móvil ve `/admin`. El administrador también se puede crear con correo (`crear-admin`). | Opcional |
| `SUPPORT_CONTACT` | Texto con la forma de contactar con usted (por ejemplo `WhatsApp 600 123 456`). Se muestra en «He olvidado mi clave». | Recomendable ponerla |
| `ANDROID_PACKAGE` | Opcional. Nombre del paquete de la app de Android (por ejemplo `es.klyp.alquileres`). Ver «App en Google Play». | Solo para Google Play |
| `ANDROID_SHA256` | Opcional. Huellas SHA-256 de la firma de la app de Android, separadas por comas. | Solo para Google Play |
| `PLAY_URL` | Opcional. Enlace a la ficha de Google Play. Póngalo solo cuando la app ya esté publicada: entonces la guía de instalación ofrece Google Play a quien usa Android. | Solo para Google Play |
| `PRIVACY_OWNER` | Nombre o empresa responsable de los datos. Sale en `/privacidad`. | Necesaria para Google Play |
| `PRIVACY_NIF` | NIF del responsable. | Necesaria para Google Play |
| `PRIVACY_ADDRESS` | Domicilio del responsable. | Necesaria para Google Play |
| `PRIVACY_EMAIL` | Correo para temas de privacidad y para pedir el borrado de la cuenta. | Necesaria para Google Play |
| `INE_IPC_SERIE` | Opcional. Serie del INE para la calculadora del IPC. Por defecto `IPC251856` (variación anual del IPC general). | No hace falta |
| `TZ` | Zona horaria para calcular "hoy" y los retrasos | `Europe/Madrid` |
| `PORT` | Puerto | `3000` |
| `DATA_DIR` | Carpeta de datos | `/data` |

## Tener la app en el móvil

- Quien entra desde el navegador del móvil ve en **Inicio** un recuadro «Tenga la app en la pantalla de su móvil» con los botones «Ver cómo» y «Ahora no». Si pulsa «Ahora no», no vuelve a salir en ese móvil; la guía sigue en **Cuenta → Tener la app en el móvil**.
- La guía explica paso a paso, con dibujos, cómo añadirla en iPhone/iPad (Safari → Compartir → «Añadir a pantalla de inicio») y en Android (Chrome → tres puntos → «Instalar aplicación»). En Android, si el navegador lo permite, sale un botón «Instalar la app» que lo hace de un toque.
- Si la app ya está instalada (o se abre desde la app de Google Play), no se muestra nada de esto.

## App en Google Play

La app de Android es un «envoltorio» que abre `https://alquileres.klyp.es` a pantalla completa. Los cambios de la web llegan solos a la app: no hay que volver a subirla a Google Play salvo que cambie el icono o el nombre.

1. Entre en https://www.pwabuilder.com, escriba la dirección de la app y pulse **Package for stores → Android**. Ponga un nombre de paquete (por ejemplo `es.klyp.alquileres`, no se puede cambiar después) y descargue el ZIP. Dentro vienen el fichero `.aab` para subir a Google Play, la clave de firma (**guárdela en un sitio seguro: sin ella no se pueden publicar actualizaciones**) y un `assetlinks.json`.
2. En Coolify añada `ANDROID_PACKAGE` con el nombre del paquete y `ANDROID_SHA256` con la huella que aparece en ese `assetlinks.json`. Vuelva a desplegar y compruebe que `https://alquileres.klyp.es/.well-known/assetlinks.json` muestra esos datos.
3. Cree la cuenta de desarrollador en https://play.google.com/console (25 $, una sola vez) y suba el `.aab`.
4. Google Play firma la app con su propia clave. En Play Console → **Integridad de la app → Firma de apps** copie la huella **SHA-256** de la «clave de firma de apps» y añádala a `ANDROID_SHA256` separada por una coma de la anterior. Si falta, la app se abre con una barra de dirección arriba.
5. Cuando la app esté publicada, ponga su enlace en `PLAY_URL` (por ejemplo `https://play.google.com/store/apps/details?id=es.klyp.alquileres`).

Los textos de la ficha (nombre, descripciones, borrador de «Seguridad de los datos»), las capturas, la imagen de cabecera y el icono en todos los tamaños están en la carpeta `tienda/` (ver `tienda/textos-google-play.md`).

En el formulario de Google Play ponga como política de privacidad `https://alquileres.klyp.es/privacidad` y como dirección para borrar la cuenta `https://alquileres.klyp.es/borrar-cuenta`.

## Avisos en el móvil

- **Activarlos:** en la app, **Más → Avisos en el móvil → Activar los avisos** (el móvil pregunta si los permite). En Inicio aparece una vez el recuadro «¿Le avisamos si alguien se retrasa?».
- **Cuándo llegan:** cada día a partir de las **10:00** (hora de `TZ`), el servidor revisa los alquileres que han pasado su día de pago sin pagar (sin contar los que están en un acuerdo de pago) y manda **un aviso por propietario** con los nuevos: «Ana Ruiz no ha pagado el alquiler de diciembre (650 €)» o, si hay varios, «Tienen pagos atrasados: Ana y Pedro. En total 1.300 €». **Cada mes impagado se avisa una sola vez.** Al pulsar el aviso se abre Pendiente.
- **Dónde funcionan:** Android (Chrome y la app de Google Play) y ordenador. En **iPhone** solo con la app añadida a la pantalla de inicio (iOS 16.4 o posterior); la pantalla lo explica y enlaza a la guía.
- «Enviarme un aviso de prueba» comprueba que llegan. «Desactivar los avisos en este móvil» los quita.
- **Cómo funciona:** avisos web estándar (Web Push) sin servicios de pago. El servidor firma cada aviso con su propia clave (se crea sola la primera vez y se guarda en la base de datos) y solo «despierta» al móvil; el texto lo pide el móvil a la app, así nunca viaja por fuera. El servidor necesita poder conectarse por internet a los servicios de avisos de Google, Apple y Mozilla.
- **También los reciben** las personas que ayudan (con permiso de cobros, acuerdos o reclamar pagos), las gestorías y sus empleados (con esos mismos permisos), de todos los alquileres que llevan. El texto dice de quién es cada alquiler: «… (de Antonio García)».

## Calculadora del IPC y plantilla de Excel (captación)

Dos páginas públicas para atraer visitas desde Google, sin entrar en la app:

- **`/calculadora-ipc-alquiler`**: se escribe la renta actual, se elige el mes del IPC (o «Otro porcentaje», por ejemplo para el IRAV) y sale la renta nueva. Incluye una invitación a probar la app y el formulario de la plantilla.
  - El servidor descarga solo del INE la variación anual del IPC general cada 12 horas (serie `IPC251856`; se puede cambiar con la variable `INE_IPC_SERIE`). Si el INE no responde, se usa lo último guardado.
  - En `/admin` → «IPC para la calculadora» se ve el último dato descargado y se puede corregir o añadir un mes a mano. **Después de desplegar, compruebe que los datos coinciden con los del INE.**
- **`/plantilla-excel-alquileres`**: para recibir la plantilla hay que escribir el correo y **marcar la casilla de consentimiento** para recibir comunicaciones comerciales. La plantilla se envía sola por correo (SMTP de `/admin`).
  - El Excel tiene cuatro hojas: «Cómo usarla», «Cobros» (un inmueble por fila y un mes por columna, con totales), «Gastos» (con lista de conceptos) y «Resumen para la Renta» (cobrado, gastos y rendimiento por inmueble). Se genera en el servidor, sin librerías.
  - Se guarda el correo, la fecha, la IP y el texto exacto del consentimiento, como prueba. Cada correo lleva un enlace de baja (`/baja?t=…`) y la cabecera `List-Unsubscribe`.
  - Como mucho se envía una vez cada 15 minutos al mismo correo, y 5 envíos cada 15 minutos desde la misma conexión.
  - El texto del correo se cambia en `/admin` → «Textos de los mensajes» → «Plantilla de Excel…».
  - En `/admin` → «Correos captados en la web» está la lista, con quién se ha dado de baja, y se descarga en CSV. **No escriba a los que están de baja.**
- La política de privacidad explica este uso del correo.

## Privacidad y borrar la cuenta

- **`/privacidad`**: política de privacidad. Explica que el responsable de los datos de las cuentas es quien ofrece la app (variables `PRIVACY_*`) y que, de los datos de inquilinos que apunta cada propietario, el responsable es el propietario y la app solo los guarda por encargo suyo. Mientras falte alguna variable, en su lugar se lee «(pendiente de completar)». **Revise el texto** (sobre todo dónde está el servidor y qué servicios usa) y, si puede, que lo mire un asesor.
- **`/borrar-cuenta`**: explica cómo borrar la cuenta y lleva a la app.
- En la app, **Cuenta → Borrar mi cuenta**: pide la clave y borra **al momento y sin vuelta atrás** la cuenta, sus inmuebles, inquilinos, cobros, acuerdos, facturas de suministros y de alquiler (con sus PDF), las invitaciones y el acceso de quienes le ayudan. Antes avisa de que la ley obliga a guardar las facturas emitidas y que las descargue desde Impuestos. Si quien lo borra es un usuario autorizado, solo se borra su cuenta; los alquileres de quien le invitó no se tocan.
- Las cuentas de administrador no se pueden borrar así.
- Al crear la cuenta (o la contraseña tras una invitación) se avisa de que se acepta la política de privacidad, con el enlace. También hay enlace en Cuenta y en la página de inicio.

## Configurar el correo (SMTP)

En `/admin`, apartado **Correo para enviar las facturas (SMTP)**: servidor, puerto, seguridad, usuario, contraseña, dirección y nombre del remitente y, si quiere, una dirección para las respuestas. Después pulse **Enviar prueba** para comprobarlo.

| Proveedor | Servidor | Puerto | Seguridad |
|---|---|---|---|
| Gmail / Google Workspace | `smtp.gmail.com` | 587 | STARTTLS, con una «contraseña de aplicación» de Google |
| Outlook / Microsoft 365 | `smtp.office365.com` | 587 | STARTTLS |
| La mayoría de hostings | el que indique su proveedor | 465 o 587 | SSL/TLS o STARTTLS |

- La contraseña se guarda en la base de datos (`/data/klyp.db`) tal cual, porque el servidor la necesita para enviar. Proteja el volumen `/data` y sus copias de seguridad, y use una contraseña de aplicación o una cuenta solo para esto.
- En el VPS, algunos proveedores bloquean el puerto 25; use 587 o 465.
- Para que los correos no acaben en «no deseado», el dominio del remitente debe tener SPF y DKIM configurados con su proveedor de correo.

## Textos de los mensajes (superadmin)

En `/admin` → **Textos de los mensajes** se cambian **todos** los textos que envía la app. Cada uno tiene su asunto (si es un correo), su texto, las variables que admite (pulsándolas se insertan), una vista previa con datos de ejemplo y el botón **Restaurar el original**. Si se usa una variable que no existe en ese mensaje, no deja guardarlo.

| Mensaje | Por dónde sale |
|---|---|
| Recordatorio de lo que debe un inquilino | WhatsApp o correo del móvil (botón Contactar) |
| Factura de suministro desde el móvil | WhatsApp, correo del móvil o «Enviar el PDF como archivo» |
| Condiciones de un acuerdo de pago | WhatsApp |
| Factura de suministro por correo | Correo de la app, con el PDF |
| Factura de alquiler por correo | Correo de la app, con el PDF (también la automática) |
| Activación de la cuenta | Correo de la app |
| Cuenta creada por el superadmin | Correo de la app |
| Invitación a una persona sin cuenta | Correo de la app |
| Invitación a una persona que ya tiene cuenta | Correo de la app |
| Correo de prueba del SMTP | Correo de la app |

## IA para leer facturas

En `/admin` → **IA para leer facturas**: proveedor, clave API y modelo (vacío = el recomendado), con botón **Probar**, que envía una factura de ejemplo y muestra lo que ha leído.

| Proveedor | Dónde sacar la clave | Modelo recomendado |
|---|---|---|
| Gemini (Google) | Google AI Studio. La suscripción Gemini Pro de la app **no** incluye la API. | `gemini-2.5-flash` |
| ChatGPT (OpenAI) | platform.openai.com | `gpt-4.1-mini` |
| Claude (Anthropic) | console.anthropic.com | `claude-opus-5-5` |

- Cada lectura la cobra el proveedor (normalmente céntimos). La clave se guarda en la base de datos, como la contraseña SMTP.
- Los nombres de modelo de Gemini y ChatGPT cambian con frecuencia: si «Probar» da error de modelo, escriba en «Modelo» uno vigente de la web del proveedor.
- El servidor necesita salida a internet hacia el proveedor elegido (`generativelanguage.googleapis.com`, `api.openai.com` o `api.anthropic.com`).

## Crear un administrador con correo y clave

Además de `ADMIN_PHONE`, se puede crear una cuenta de administrador desde la consola, en la carpeta del proyecto:

```bash
python server.py crear-admin correo@ejemplo.com suclave
```

Esa cuenta entra en `/admin` con el correo y la clave. Si el correo ya existe, el comando le cambia la clave. En Docker: `docker compose exec app python server.py crear-admin correo@ejemplo.com suclave` (el nombre del servicio puede variar).

## Probar en local

Con Python 3.10 o superior:

```bash
python server.py
```

Con Docker:

```bash
docker compose up --build
```

En los dos casos se abre en http://localhost:3000. Para ver el panel de administración en local, copie `.env.example` como `.env`, ponga su móvil en `ADMIN_PHONE` y regístrese con ese móvil.

## Desplegar en Contabo con Coolify

Los nombres de los menús de Coolify pueden variar un poco según la versión.

### 1. Servidor

1. Contrate un VPS en Contabo con Ubuntu 24.04. Coolify recomienda al menos 2 núcleos y 2 GB de RAM.
2. Entre por SSH e instale Coolify:

   ```bash
   curl -fsSL https://cdn.coollabs.io/coolify/install.sh | sudo bash
   ```

3. Abra `http://IP-DEL-SERVIDOR:8000` y cree la cuenta de administrador de Coolify.
4. Deje abiertos los puertos 22, 80 y 443. El 8000 es el panel de Coolify.

### 2. Dominio

En la zona DNS de `klyp.es`, cree un registro de tipo **A** con nombre `alquileres` que apunte a la IP del VPS de Contabo (y uno **AAAA** si usa IPv6). Compruebe que resuelve antes de desplegar: `nslookup alquileres.klyp.es` debe devolver esa IP. Si no, Coolify no podrá pedir el certificado HTTPS.

### 3. Código

Suba esta carpeta a un repositorio Git (GitHub o GitLab). `.gitignore` ya deja fuera `data/` y `.env`.

### 4. Aplicación en Coolify

1. **New Resource** y elija el repositorio (público, o privado conectando la GitHub App de Coolify).
2. **Rama:** la que tenga la versión a publicar (hoy, `suministros-contratos-permisos`, o `main` cuando se fusione).
3. **Build Pack:** `Dockerfile`.
4. **Ports Exposes:** `3000`.
5. **Domains:** `https://alquileres.klyp.es` (con `https://`). Coolify pide el certificado HTTPS solo.
6. **Environment Variables:** `PUBLIC_URL=https://alquileres.klyp.es` y `SUPPORT_CONTACT` con su forma de contacto (por ejemplo `WhatsApp 600 123 456`).
7. **Persistent Storage:** añada un volumen (Volume Mount) con destino `/data`. **Sin este paso los datos se pierden en cada despliegue.**
8. **Health Check:** ruta `/healthz`, puerto `3000`.
9. Pulse **Deploy**.

### 5. Primer uso

1. En Coolify, abra la pestaña **Terminal** de la aplicación y cree su administrador (use una clave larga):

   ```bash
   python server.py crear-admin su-correo@ejemplo.com SU_CLAVE
   ```

2. Entre en `https://alquileres.klyp.es/admin` con ese correo y esa clave.
3. **Configure el correo (SMTP) antes de nada** y envíese una prueba: sin él nadie puede registrarse. El remitente debe ser una dirección de `klyp.es` (por ejemplo `facturas@klyp.es`), con SPF y DKIM configurados en el DNS de `klyp.es`, para que los correos no acaben en «no deseado».
4. Ajuste los planes y límites. Los propietarios se dan de alta en `https://alquileres.klyp.es/app?registro`.

## Copias de seguridad

Todo está en el volumen `/data`. Programe una copia periódica de ese volumen (Coolify permite copias a un almacenamiento S3, o puede copiar la carpeta del volumen desde el VPS).

## Problemas habituales

- **"unable to open database file" al arrancar:** el volumen `/data` no deja escribir al usuario del contenedor (id 10001). Pasa si se monta una carpeta del servidor en lugar de un volumen. Use un volumen, o dé permisos: `chown -R 10001:10001 /ruta/de/la/carpeta`.
- **No aparece el panel de administración:** entre en `/admin` con la cuenta creada con `crear-admin`. Si usa `ADMIN_PHONE`, debe coincidir con el móvil de la cuenta, solo con números (por ejemplo `600123456`), y tras cambiarla hay que volver a desplegar.
- **El certificado HTTPS no se emite:** el registro DNS de `alquileres.klyp.es` aún no apunta al VPS, o los puertos 80 y 443 están cerrados.
- **Los enlaces de las facturas salen con otra dirección:** revise `PUBLIC_URL`.
- **La hora no cuadra:** revise la variable `TZ`.

## Asesores fiscales (gratis)

- **Alta:** en `/app?registro=asesor` (o desde `/profesionales`, «¿Es asesor fiscal?»), o cuando un propietario le invita.
- **Invitar:** el propietario va a **Más → Mi asesor fiscal**, escribe su nombre y correo y le llega un correo para entrar. «Quitarle el acceso» lo corta al momento.
- **Qué ve el asesor:** la lista de los propietarios que le han dado acceso, con el informe anual (PDF) y las facturas (ZIP) de cada uno, y un botón para descargar todo de todos de una vez. No ve ni puede cambiar nada más. Su cuenta es gratis y no tiene plan.

## Recomiende Kobro

- En **Más → Recomiende Kobro** cada usuario tiene su enlace (`/?ref=CÓDIGO`) para enviarlo por WhatsApp o copiarlo.
- Si un propietario crea su cuenta con ese enlace, **los dos tienen 2 meses del plan Básico gratis** (si ya tenían una prueba, se alarga). La portada guarda el código aunque la persona navegue antes de registrarse.
- En `/admin` cada usuario muestra «Recomendado por…» y cuántas recomendaciones lleva. Las ventajas para gestorías y asesores que recomiendan se acuerdan a mano.

## Pendiente para más adelante

- Cobro automático de las suscripciones (por ejemplo con Stripe).
- Cumplimiento de VERI*FACTU en las facturas de alquiler.
- Envío de las facturas por WhatsApp sin intervención (API de WhatsApp Business de Meta).
- Dominio propio para Kobro (hoy `alquileres.klyp.es`): cambiar también `PUBLIC_URL` en Coolify.
- Textos de correo personalizados en `/admin` antes del cambio de nombre: si alguno dice «KLYP Alquileres», cámbielo a mano o pulse «Restaurar el original».
- Acceso por código SMS en lugar de clave (necesita un proveedor de SMS de pago).
