# NOVA AI v80.2 — Comunicación inteligente + diccionario

## ▶ Abrir NOVA

**https://proyect12-afk.github.io/NOVA/**

Abre ese enlace directamente en el navegador. No hace falta descargar ni abrir
`index.html` desde GitHub: la vista del repositorio muestra el código, no la app.

Asistente personal en **un solo archivo HTML**. Cerebro local + detección de la situación del usuario + búsqueda unificada en Google/Wikipedia y GitHub cuando hace falta.

## Qué incluye

- **Comunicación inteligente**: antes de responder, NOVA detecta la situación del mensaje (empatía, ansiedad, duelo, crisis, celebración, tono formal, escuela, trabajo, técnica, ayuda urgente, etc.) y ajusta el tono. No cambia los hechos ni inventa datos.
- **Detección visible**: pregunta «¿Qué detectas en mi mensaje?» o escribe «detecta esto: …» para ver la situación, el tono y la intención que usa el cerebro.
- **Voz sin internet**: botón 🔊 en la cabecera y «🔊 Escuchar» en cada respuesta. Usa la voz del navegador; no necesita claves ni conexión.
- **Cerebro local**: base escolar, aprendizaje con `aprende: pregunta => respuesta`, notas y memoria en el navegador.
- **Internet por necesidad**: si NOVA no sabe, la respuesta es dudosa o pides algo reciente, busca el tema en DuckDuckGo/Wikipedia y muestra fuentes con enlace a Google.
- **GitHub integrado**: busca repositorios públicos con lenguaje, estrellas y licencia. Consultas: `busca en github ...`, `repositorios de ...`, o pide código/proyectos y NOVA decide buscar también en GitHub.
- **Token opcional**: se guarda en `localStorage` (`nova_key_github`) para subir el límite de la API de GitHub. Sin token funciona igual, con menos peticiones.
- **Privacidad**: solo se envía el tema corto; nunca la conversación completa ni datos personales. Con `curiosidad off` o los interruptores se desactiva la búsqueda. Sin conexión responde con cerebro local.
- **Modos**: NOVA Work, Crear/Estudio y Studio siguen funcionando y ocultan los extras del inicio.
- **Archivos reales**: Word, Excel, PowerPoint, TXT/CSV/JSON/Markdown, código, páginas web y ZIP.

## Uso

Abre `index.html` en un navegador. No requiere servidor, build ni dependencias externas obligatorias.

Ejemplos para probar:

- `¿Qué es una célula?` → respuesta local, 0 búsquedas.
- `Me siento muy triste y solo` → respuesta empática, sin inventar datos.
- `¿Qué detectas en mi mensaje?` → muestra situación, tono e intención detectados.
- `Hazme un Excel de presupuesto mensual` → archivo descargable real.
- `Dame noticias de hoy sobre inteligencia artificial` → búsqueda web con fuentes.
- `busca en github repositorios sobre react` → resultados de la API de GitHub.

## Publicación en GitHub Pages

1. Sube este contenido a un repositorio (rama `main`).
2. En el repositorio: **Settings → Pages → Source: Deploy from a branch → main / root → Save**.
3. La URL será `https://<usuario>.github.io/<repositorio>/`.

El archivo `index.html` es la raíz del sitio. La copia con nombre versionado
`NOVA_AI_v80_2_COMUNICACION_INTELIGENTE.html` queda disponible por si quieres
abrir o comparar exactamente esta versión. La versión anterior se conserva en
`NOVA_AI_v78_0_UNIFICADO_GITHUB.html` y en el historial de Git.

## Notas

- GitHub no permite `fetch` directo a `google.com/search` desde un HTML por CSP; por eso se usa DuckDuckGo/Wikipedia y se ofrece enlace a Google.
- Las claves de proveedores de IA se guardan en el navegador, no en el repositorio.
- La preferencia de comunicación y la voz se guardan en `localStorage`; pueden perderse si el navegador limpia el almacenamiento de archivos locales.
- NOVA puede equivocarse: verifica la información importante.
