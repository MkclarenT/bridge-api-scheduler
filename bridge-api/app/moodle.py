import httpx
import logging
from app.config import MOODLE_URL, MOODLE_TOKEN, MOODLE_COURSE_IDS

logger = logging.getLogger("uvicorn")

async def _llamar_moodle(funcion: str, params: dict) -> dict | list:
    """
    Llama a cualquier función de la API REST de Moodle.
    Todas las funciones de Moodle usan el mismo endpoint webservice/rest/server.php
    """
    url = f"{MOODLE_URL}/webservice/rest/server.php"

    payload = {
        "wstoken":          MOODLE_TOKEN,
        "wsfunction":       funcion,
        "moodlewsrestformat": "json",
        **params,
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(url, data=payload)

    if resp.status_code != 200:
        raise RuntimeError(f"Moodle respondió {resp.status_code}: {resp.text}")

    data = resp.json()

    # Moodle devuelve errores como JSON con la clave "exception", no como HTTP error
    if isinstance(data, dict) and "exception" in data:
        raise RuntimeError(f"Error de Moodle: {data.get('message', data)}")

    return data


async def obtener_inscritos_por_curso(course_id: int) -> list[dict]:
    """
    Devuelve la lista de usuarios inscritos en un curso, incluyendo
    la fecha en que se inscribieron (timestart / timecreated).
    """
    resultado = await _llamar_moodle(
        "core_enrol_get_enrolled_users",
        {"courseid": course_id},
    )
    return resultado


async def obtener_todas_las_inscripciones_nuevas(desde_timestamp: int) -> list[dict]:
    """
    Recorre todos los cursos configurados en MOODLE_COURSE_IDS y devuelve
    solo las inscripciones cuyo timestamp de inscripción es posterior a 'desde_timestamp'.
    """
    nuevas = []

    if not MOODLE_COURSE_IDS:
        return nuevas
        
    lista_course_ids = [
        int(id_clean.strip()) 
        for id_clean in MOODLE_COURSE_IDS.split(",") 
        if id_clean.strip().isdigit()
    ]

    for course_id in lista_course_ids:
        try:
            usuarios = await obtener_inscritos_por_curso(course_id)
        except Exception as e:
            print(f"Saltando curso {course_id} debido a un error: {e}")
            continue

        for usuario in usuarios:
            inscripciones = usuario.get("enrolments", [])
            timestamps = [
                e.get("timecreated") or e.get("timestart") or 0
                for e in inscripciones
            ]
            timestamp_inscripcion = max(timestamps, default=0)

            if timestamp_inscripcion >= desde_timestamp:
                nuevas.append({
                    "user_id":       usuario["id"],
                    "user_email":    usuario.get("email", ""),
                    "user_fullname": usuario.get("fullname", ""),
                    "course_id":     course_id,
                    "course_name":   usuario.get("coursename", f"Curso {course_id}"),
                })

    return nuevas


# ── NUEVAS FUNCIONES PARA EL MVP (ZOHO ➔ MOODLE) ───────────────────────────────

async def buscar_o_crear_usuario_moodle(email: str, nombre: str = "Socio", apellido: str = "Club") -> int:
    """
    Busca un usuario en Moodle por su email. Si no existe, lo crea automáticamente.
    Devuelve el ID interno del usuario en Moodle.
    """
    # 1. INTENTAR BUSCAR EL USUARIO
    logger.info(f"Buscando si el correo {email} ya existe en Moodle...")
    try:
        usuarios = await _llamar_moodle(
            "core_user_get_users_by_field",
            {
                "field": "email",
                "values[0]": email
            }
        )
        
        if isinstance(usuarios, list) and len(usuarios) > 0:
            user_id = usuarios[0]["id"]
            logger.info(f"Socio encontrado en Moodle con ID: {user_id}")
            return user_id
            
    except Exception as e:
        logger.warning(f"Nota en búsqueda de usuario: {str(e)}. Procediendo a validar creación.")

    # 2. CREAR EL USUARIO SI NO EXISTE
    logger.info(f"El correo {email} no existe. Creando nuevo usuario en Moodle...")
    
    # Generamos un username limpio basado en el correo
    username_propuesto = email.split("@")[0].lower().replace(".", "").replace("_", "")
    
    
    params_crear = {
        "users[0][username]": username_propuesto,
        "users[0][email]": email,
        "users[0][firstname]": nombre,
        "users[0][lastname]": apellido,
        "users[0][password]": "SocioMoodle2026*",
        "users[0][preferences][0][type]": "auth_forcepasswordchange",
        "users[0][preferences][0][value]": "1" # <-- Obliga a cambiarla al entrar
    }
    resultado_crear = await _llamar_moodle("core_user_create_users", params_crear)
    
    if isinstance(resultado_crear, list) and len(resultado_crear) > 0:
        nuevo_id = resultado_crear[0]["id"]
        logger.info(f"Nuevo usuario creado con éxito en Moodle. ID asignado: {nuevo_id}")
        return nuevo_id
    else:
        raise RuntimeError(f"Moodle no retornó una estructura de usuario válida al crear: {resultado_crear}")


async def matricular_usuario_en_curso(user_id: int, course_id: int) -> bool:
    """
    Inscribe dinámicamente a un estudiante en un curso específico usando enrol_manual_enrol_users.
    Devuelve True si el enrolamiento fue exitoso.
    """
    logger.info(f"Matriculando al usuario ID {user_id} en el curso ID {course_id}...")
    
    params_matricula = {
        "enrolments[0][roleid]": 5,        # ID del rol por defecto en Moodle para 'Estudiante' (Student)
        "enrolments[0][userid]": user_id,
        "enrolments[0][courseid]": course_id
    }
    
    # Esta función de Moodle no retorna contenido estructurado si tiene éxito (retorna un response vacío o null)
    # Por lo tanto, si la llamada pasa sin disparar excepciones de _llamar_moodle, fue exitosa.
    await _llamar_moodle("enrol_manual_enrol_users", params_matricula)
    return True