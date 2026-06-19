import logging
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI

from app.config import validar_config
from app import scheduler  # Importamos tu propio scheduler unificado

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger(__name__)


# ── Ciclo de vida ─────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. Validamos que existan las credenciales y configuraciones en el .env
    validar_config()

    # 2. Arrancamos tu bucle infinito de polling en segundo plano sin bloquear la API
    asyncio.create_task(scheduler.iniciar_polling())
    log.info("Bridge API arrancada exitosamente.")

    yield

    # 3. Al apagar el servidor, le avisamos al bucle que se detenga limpiamente
    scheduler.detener_polling()
    log.info("Bridge API detenida.")


# ── App ───────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Bridge API: Moodle → Zoho CRM",
    description="Sincroniza periódicamente inscripciones de Moodle con contactos en Zoho CRM",
    version="2.0.0",
    lifespan=lifespan,
)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "bridge-api"}


@app.post("/sync/run-now", summary="Fuerza una revisión inmediata sin esperar al intervalo")
async def forzar_sincronizacion():
    """Útil para pruebas: dispara un ciclo manual utilizando el motor de scheduler.py."""
    log.info("Disparando sincronización manual desde el endpoint...")
    
    # Llamamos a la función interna del scheduler que consulta Moodle y actualiza Zoho
    await scheduler._ciclo_de_revision()
    
    return {"status": "ok", "message": "Revisión manual ejecutada con éxito"}