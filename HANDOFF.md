# HANDOFF - Saiddix (cloud)

## Estado
- Paquete listo para desplegar en Render (backend FastAPI) + frontend estático.
- Cerebro 100% propio en Python (ackend/colmena.py): sin Groq, sin GROQ_API_KEY, sin APIs externas de pago.
- Consulta en tiempo real fuentes abiertas gratuitas (Wikipedia API pública) para fundamentar respuestas.
- Fallback local automático en frontend si la nube falla o está despertando.

## Archivos clave
- index.html: UI Saiddix (chat libre, animación de estado/procesamiento, fallback local).
- config.js: window.API_BASE_URL.
- ackend/main.py: API FastAPI (/health, /api/models, /api/chat SSE).
- ackend/colmena.py: motor "La Colmena" (intención + historial + Wikipedia + respuesta académica + streaming).
- ackend/requirements.txt: dependencias ligeras.
- ender.yaml: despliegue Render.

## Notas técnicas
- POST /api/chat acepta stream=true (SSE) y stream=false (JSON).
- Respuestas incluyen X-Accel-Buffering: no para streaming fluido.
- CORS configurable por ALLOWED_ORIGINS.
- No se requieren claves ni tokens para probar el chat.

## Pendiente fuera de este entorno
- Commit/push al repo GitHub y verificación de deploy en Render con URL real.
- Prueba end-to-end en navegador contra backend despierto.
