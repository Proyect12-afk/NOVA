# Saiddix

Saiddix es una asistente de chat en español. El frontend es una sola página web (index.html) y el cerebro es un backend en Python (FastAPI) **100% propio** (sin APIs externas ni claves). Está lista para desplegar en Render (sin instalar nada en local).

## Arquitectura

`
navegador → index.html + config.js → POST /api/chat (SSE) → backend/main.py (FastAPI, puerta) → backend/colmena.py ("La Colmena", cerebro propio Python) → Wikipedia pública (consulta en tiempo real, sin API key)
                                                                  ↘ si la nube falla/despierta → modo repuesto local (cerebro en el navegador)
`

| Pieza | Qué hace |
| --- | --- |
| index.html | UI completa de Saiddix. Acceso libre (sin login/clave). Muestra estado + animación de procesamiento. Usa /api/chat (formato OpenAI/SSE) y pinta la respuesta en vivo. Si la nube falla o está despertando, activa **modo repuesto local** automáticamente y muestra un aviso discreto; al volver la nube, el siguiente mensaje usa la mente principal. |
| config.js | Define window.API_BASE_URL (URL pública del backend en Render, sin barra final). |
| ackend/main.py | Puerta FastAPI: CORS, validación Pydantic, /health, /api/models, /api/chat (SSE con X-Accel-Buffering: no). Importa la mente desde ackend/colmena.py. |
| ackend/colmena.py | **"La Colmena"** (cerebro propio): analiza intención e historial, consulta Wikipedia pública en tiempo real (sin clave), y redacta respuestas estructuradas con rigor universitario. Mantiene la base temática original de NOVA. |
| ender.yaml | Blueprint de Render: instala ackend/requirements.txt y arranca uvicorn backend.main:app --host 0.0.0.0 --port . |

## Cumplimiento / auditoría

- **Acceso 100% libre:** sin modal bloqueante, sin pedir token/API key ni registro para probar el chat.
- **Sin dependencias de APIs externas:** no usa Groq ni GROQ_API_KEY. ackend/requirements.txt solo incluye librerías ligeras (astapi, uvicorn[standard], pydantic, httpx).
- **Motor de repuesto (fallback):** si /api/chat falla o Render está despertando, Saiddix responde con el cerebro local y muestra "Modo repuesto activo." (discreto). Hace un GET /health en segundo plano para despertar Render y reconecta automáticamente en el siguiente mensaje.
- **Mente universitaria:** ackend/colmena.py cubre matemáticas, ciencias, salud, historia/sociales, lengua, arte/deporte, tecnología, programación, ofimática y estudio; exige rigor (definir, causas, separar hechos/opiniones, no inventar fuentes), paso a paso y Markdown.

## Despliegue gratis en Render (3 pasos)

1. **Sube el repo a GitHub** (con ender.yaml en la raíz). En [dashboard.render.com](https://dashboard.render.com): **New > Blueprint** > conecta el repo > **Apply**. (Render instala dependencias y arranca el backend gratis).
2. **Verifica el backend**: abre https://<tu-servicio>.onrender.com/health y confirma "engine": "saiddix-colmena" y "external_api_keys_required": false.
3. **Conecta el frontend**: en config.js pon window.API_BASE_URL = "https://<tu-servicio>.onrender.com"; (sin barra final). Publica index.html y config.js juntos en hosting estático (Render Static Site / GitHub Pages / Netlify).

> Nota plan gratis: Render duerme el servicio tras ~15 min sin uso; la primera respuesta puede tardar ~30-60 s. Saiddix hace GET /health al abrir y, si aún no responde, usa el **modo repuesto local** hasta que la nube despierte.

## Variables de entorno (backend)

- ALLOWED_ORIGINS (opcional; en producción pon el dominio del frontend)
- MAX_TOKENS, MAX_HISTORY_MESSAGES, WIKI_TIMEOUT, SYSTEM_PROMPT (opcionales)

## Pruebas locales (opcionales)

`ash
pip install -r backend/requirements.txt
uvicorn backend.main:app --reload --port 8000
`

Luego sirve index.html+config.js con un servidor estático y apunta API_BASE_URL a http://localhost:8000.
