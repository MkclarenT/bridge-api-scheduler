import httpx
from app.config import MOODLE_URL, MOODLE_TOKEN, MOODLE_COURSE_IDS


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

    # Ahora sí iteramos sobre IDs numéricos reales e individuales
    for course_id in lista_course_ids:
        try:
            usuarios = await obtener_inscritos_por_curso(course_id)
        except Exception as e:
            print(f"⚠️ Saltando curso {course_id} debido a un error: {e}")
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
