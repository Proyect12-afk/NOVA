# NOVA AI v78.0 — Local + Google + GitHub

Asistente personal en **un solo archivo HTML**。 Cerebro local + búsqueda unificada en Google/Wikipedia y GitHub cuando hace falta.

## Qué incluye

- **Cerebro local**: 326 temas escolares, aprendizaje con `aprende: pregunta => respuesta`, notas y memoria en el navegador.
- **Internet por necesidad**: si NOVA no sabe, la respuesta es dudosa o pides algo reciente, busca el tema en DuckDuckGo/Wikipedia y muestra fuentes con enlace a Google.
- **GitHub integrado**: busca repositorios públicos con lenguaje, estrellas y licencia. Consultas: `busca en github ...`, `repositorios de ...`, o pide código/proyectos y NOVA decide buscar también en GitHub.
- **Token opcional**: se guarda en `localStorage` (`nova_key_github`) para subir el límite de la API de GitHub. Sin token funciona igual, con menos peticiones.
- **Privacidad**: solo se envía el tema corto; nunca la conversación completa ni datos personales. Con `curiosidad off` o los interruptores se desactiva la búsqueda. Sin conexión responde con cerebro local.
- **Modos**: NOVA Work, Crear/Estudio y Studio siguen funcionando y ocultan los extras del inicio.

## Uso

Abre `index.html` en un navegador. No requiere servidor, build ni dependencias externas obligatorias.

Ejemplos para probar:

- `¿Qué es una célula?` → respuesta local, 0 búsquedas.
- `Dame noticias de hoy sobre inteligencia artificial` → búsqueda web con fuentes.
- `busca en github repositorios sobre react` → resultados de la API de GitHub.
- `busca una librería de python para fechas` → Google/Wikipedia + GitHub en una sola respuesta.

## Publicación en GitHub Pages

1. Sube este contenido a un repositorio (rama `main`).
2. En el repositorio: **Settings → Pages → Source: Deploy from a branch → main / root → Save**.
3. La URL será `https://<usuario>.github.io/<repositorio>/`.

El archivo `index.html` es la raíz del sitio.

## Notas

- GitHub no permite `fetch` directo a `google.com/search` desde un HTML por CSP; por eso se usa DuckDuckGo/Wikipedia y se ofrece enlace a Google.
- Las claves de proveedores de IA se guardan en el navegador, no en el repositorio.
- NOVA puede equivocarse: verifica la información importante.
