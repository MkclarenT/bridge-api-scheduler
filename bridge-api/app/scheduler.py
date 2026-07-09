import asyncio
import logging
import time

# Usamos el intervalo en minutos e importamos las variables correctas
from app.config import MOODLE_POLL_INTERVAL_MIN
from app import moodle, zoho

log = logging.getLogger(__name__)

# Guarda el timestamp de la última vez que se revisó Moodle.
_ultimo_chequeo: int = int(time.time()) - 3600


# Permite apagar el loop limpiamente al cerrar la app
_detener = False


def _separar_nombre(fullname: str) -> tuple[str, str]:
    """'Juan García López' → ('Juan', 'García López')"""
    partes = fullname.strip().split(" ", 1)
    return (partes[0], partes[1]) if len(partes) == 2 else (partes[0], ".")


async def _procesar_inscripcion(inscripcion: dict):
    """
    Sincroniza una inscripción individual de Moodle:
    1. Busca o crea la Persona (Socio) en Contacts.
    2. Crea de forma obligatoria un registro en el módulo personalizado Matriculas.
    """
    nombre, apellido = _separar_nombre(inscripcion["user_fullname"])
    email = inscripcion["user_email"]
    curso_nombre = inscripcion["course_name"]

    try:
        # 1. Buscar si la persona ya existe en el CRM (Módulo Personas)
        contacto = await zoho.buscar_contacto_por_email(email)

        if contacto:
            zoho_id = contacto["id"]
            log.info("Socio existente encontrado | email=%s | zoho_id=%s", email, zoho_id)
        else:
            # 2. Si no existe, crear primero la Persona en Contacts
            log.info("Socio nuevo detectado. Creando registro en Personas...")
            resultado_contacto = await zoho.crear_contacto(
                nombre=nombre,
                apellido=apellido,
                email=email
            )
            # La API v6 de Zoho devuelve el id dentro de details
            zoho_id = resultado_contacto["details"]["id"]
            log.info("Socio creado exitosamente | zoho_id=%s", zoho_id)

        # 3. Crear siempre la Matrícula en el módulo personalizado enlazada a la Persona
        log.info("Generando registro en Matrículas para el curso: %s...", curso_nombre)
        resultado_matricula = await zoho.crear_matricula(
            zoho_contacto_id=zoho_id,
            email=email,
            curso_nombre=curso_nombre
        )
        matricula_id = resultado_matricula["details"]["id"]
        log.info("¡Matrícula procesada con éxito! | matricula_id=%s", matricula_id)

    except Exception as e:
        log.error("Error procesando inscripción de %s: %s", email, str(e))


async def _ciclo_de_revision():
    """Un solo ciclo: pregunta a Moodle y procesa lo nuevo."""
    global _ultimo_chequeo

    inicio_de_este_ciclo = int(time.time())
    log.info("Revisando inscripciones nuevas desde timestamp %d...", _ultimo_chequeo)

    try:
        # Llamamos al nombre exacto de la función en tu moodle.py
        #nuevas = await moodle.obtener_todas_las_inscripciones_nuevas(_ultimo_chequeo)
        #uevas = await moodle.obtener_todas_las_inscripciones_nuevas(0)
        # Cambia el 0 para que vuelva a escuchar solo lo nuevo
        nuevas = await moodle.obtener_todas_las_inscripciones_nuevas(_ultimo_chequeo)

        if not nuevas:
            log.info("Sin inscripciones nuevas.")
        else:
            log.info("Se encontraron %d inscripciones nuevas.", len(nuevas))
            for inscripcion in nuevas:
                await _procesar_inscripcion(inscripcion)

        # Solo avanzamos el marcador de tiempo si el ciclo fue exitoso
        _ultimo_chequeo = inicio_de_este_ciclo

    except Exception as e:
        log.error("Error consultando Moodle, se reintentará en el próximo ciclo: %s", str(e))


async def iniciar_polling():
    """Loop infinito en segundo plano mientras la API esté viva."""
    # Convertimos los minutos del .env a segundos para el sleep
    intervalo_segundos = MOODLE_POLL_INTERVAL_MIN * 60
    log.info("Polling de Moodle iniciado, cada %d minutos (%d segundos).", MOODLE_POLL_INTERVAL_MIN, intervalo_segundos)
    
    while not _detener:
        await _ciclo_de_revision()
        await asyncio.sleep(intervalo_segundos)


def detener_polling():
    global _detener
    _detener = True