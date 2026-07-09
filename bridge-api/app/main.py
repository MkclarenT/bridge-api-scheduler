import logging
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, status

from app.config import validar_config
from app import scheduler  # Importamos tu propio scheduler unificado
from app.moodle import buscar_o_crear_usuario_moodle, matricular_usuario_en_curso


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

    # 2. POLLING APAGADO: Moodle ya no busca de manera repetitiva; Zoho activa el flujo.
    # asyncio.create_task(scheduler.iniciar_polling())
    log.info("Bridge API arrancada exitosamente (Modo Webhook Activo para MVP).")

    yield

    # 3. Al apagar el servidor, le avisamos al bucle que se detenga limpiamente
    scheduler.detener_polling()
    log.info("Bridge API detenida.")


# ── App ───────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Bridge API: Moodle ⇄ Zoho CRM",
    description="Sincroniza y comunica inscripciones de Moodle y registros en tiempo real de Zoho CRM",
    version="2.1.0",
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


@app.post("/sync/probar-lectura-zoho")
async def probar_lectura_zoho():
    """
    Endpoint provisional para verificar que la API lee correctamente 
    los registros del módulo Matriculas de Zoho CRM.
    """
    import logging 
    logger = logging.getLogger("uvicorn")
    from app.zoho import obtener_matriculas_recientes
    
    logger.info("Disparando prueba de lectura desde Zoho CRM...")
    matriculas = await obtener_matriculas_recientes()
    
    if not matriculas:
        return {"status": "vacio", "message": "No se encontraron registros o hubo un error."}
        
    # Vamos a extraer una muestra en la consola para ver qué campos nos devuelve Zoho
    ejemplo = matriculas[0]
    logger.info(f"Registro encontrado de muestra: ID Zoho={ejemplo.get('id')} | Creado={ejemplo.get('Created_Time')}")
    logger.info(f"Campos disponibles en este registro: {list(ejemplo.keys())}")
    
    return {
        "status": "ok",
        "total_leidos": len(matriculas),
        "campos_detectados": list(ejemplo.keys())
    }


@app.post("/sync/nueva-matricula-zoho", summary="MVP: Registra y matricula al socio en Moodle de forma dinámica")

async def recibir_nueva_matricula_zoho(request: Request):
    logger = logging.getLogger("uvicorn")
    try:
        body = await request.body()
        if not body:
            logger.info("ℹWebhook recibió un ping de prueba o cuerpo vacío.")
            return {"status": "success", "message": "Ping recibido (cuerpo vacío)"}

        payload = await request.json()
        logger.info(f"Datos de matrícula recibidos desde Zoho CRM: {payload}")
        
        email = payload.get("email")
        codigo_mat = payload.get("codigo_matricula", "MAT-UNK")
        zoho_id = payload.get("zoho_record_id")  # ← CAPTURAMOS EL ID DEL REGISTRO DE ZOHO
        
        # 1. CAPTURAR EL ID DINÁMICO QUE ENVÍA ZOHO
        course_id_raw = payload.get("moodle_course_id")
        
        # Validaciones críticas
        if not email:
            logger.warning("Webhook incompleto: No se recibió el campo 'email'.")
            return {"status": "error", "message": "Falta el correo electrónico del socio."}
            
        if not course_id_raw:
            logger.warning(f"La matrícula {codigo_mat} no tiene un ID de curso Moodle asignado en el programa de Zoho.")
            return {"status": "error", "message": "Falta asociar el ID de curso de Moodle en Zoho."}

        # 2. CONVERTIR EL ID A ENTERO LIMPIO
        course_id = int(float(str(course_id_raw).strip()))
        
        logger.info(f"Procesando socio [{email}] para inscribir en Curso Moodle REAL ID: {course_id}...")

        # 3. Paso 1: Buscar o crear el usuario en Moodle
        moodle_user_id = await buscar_o_crear_usuario_moodle(
            email=email, 
            nombre="Socio", 
            apellido="Club"
        )

        # 4. Paso 2: Realizar la matriculación en el curso DINÁMICO obtenido
        exito_matricula = await matricular_usuario_en_curso(
            user_id=moodle_user_id, 
            course_id=course_id
        )
        
        if exito_matricula:
            logger.info(f"¡Sincronización Exitosa! {codigo_mat} procesada. Socio {email} añadido al curso Moodle {course_id}.")
            from app.zoho import actualizar_estado_matricula
            # CORRECCIÓN AQUÍ: Devolvemos el estado a Zoho CRM y forzamos el disparo del Workflow
            if zoho_id:
                logger.info(f"Actualizando estado en Zoho para el registro ID: {zoho_id}...")
                await actualizar_estado_matricula(
                    matricula_id=zoho_id, 
                    estado="Matriculado", 
                    moodle_user_id=moodle_user_id
                )
            else:
                logger.warning("⚠️ No se recibió 'zoho_record_id' en el payload. El Workflow no se disparará automáticamente.")

            return {
                "status": "success",
                "message": f"Socio matriculado con éxito en el curso {course_id}",
                "moodle_user_id": moodle_user_id
            }
        else:
            logger.error(f"Moodle aceptó al usuario pero falló la inscripción al curso {course_id}.")
            return {"status": "partial_error", "message": "Usuario gestionado, pero falló el enrolamiento."}
        
    except Exception as e:
        logger.error(f"Error crítico en el flujo del Webhook de Zoho CRM: {str(e)}")
        return {"status": "error", "message": str(e)}