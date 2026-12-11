# Kobro (by KLYP) · reglas del proyecto

App para que propietarios (y gestorías) lleven sus alquileres desde el móvil. Muchos usuarios son **personas mayores**.

## Lo más importante: diseño y facilidad de uso

El diseño, la usabilidad y la facilidad de uso son **clave**. En cada cambio:

- **Pensar en una persona de 70 años que no es experta.** Textos cortos y claros, en español de España, sin tecnicismos ni anglicismos. Tratar de usted.
- **Una acción principal por pantalla**, con un botón grande y evidente. Nada que obligue a adivinar.
- **Letra y botones grandes.** Zonas táctiles de al menos 44 px. La app tiene tamaños de texto (A− / A+): todo debe funcionar también en «Grande» y «Muy grande».
- **Los errores dicen qué hacer**, no solo qué ha fallado (por ejemplo: «Escriba el correo del cliente: le enviaremos un enlace…»).
- **Confirmar antes de borrar** y, cuando se pueda, ofrecer «Deshacer».
- **Estilo común** (el de la portada): botones redondeados (pastilla), tarjetas con esquinas de 18 px, el azul de Kobro (`--accent`), logo «Kobro» con «by KLYP» en pequeño debajo. Colores siempre con las variables de `public/styles.css` (modo claro y oscuro).
- **Revisar en el móvil antes de dar algo por terminado** (Playwright, iPhone 13): nada cortado ni partido en dos líneas, sin desplazamiento lateral, en claro y en oscuro.
- Si una función añade complejidad para el usuario, buscar la forma más sencilla aunque cueste más programarla, y avisar.

## Técnica

- **Servidor:** `server.py`, solo biblioteca estándar de Python (sin `pip install`). Base de datos SQLite.
- **Frontend:** JavaScript sin frameworks (`public/app.js`, `public/admin.js`), estilos en `public/styles.css` y `public/landing.css`.
- **Datos reales en producción:** los cambios de base de datos **solo añaden** columnas o tablas (migraciones en `init_db()`). Nunca modificar ni borrar datos existentes sin permiso expreso del usuario.
- Al cambiar ficheros de `public/`, subir la versión de la caché en `public/sw.js` (`CACHE = 'klyp-alquileres-vN'`).
- Documentar cada función nueva en `README.md`, en lenguaje sencillo.
- Despliegue: Docker / Coolify. En local: `git pull` y `docker compose up -d --build`.

## Ramas

- Trabajo actual: **`movil_v1`** (parte de `mejoras-v2`). `main` tiene la versión original.
- Hacer commit y push en la rama de trabajo salvo que el usuario diga otra cosa.

## Pendiente

- Dominio propio de Kobro (hoy `alquileres.klyp.es`).
- Pago con Stripe (web) y con Google Play (app de Android).
- Gestorías fases 2–4: empleados, marca de la gestoría en PDF, descargas en lote, asesores fiscales gratis, pago automático.
- Envío automático por WhatsApp (API de Meta) y Verifactu: aplazados por decisión del usuario.
