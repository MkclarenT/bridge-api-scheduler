import time
import httpx
import logging
from app.config import (
    ZOHO_CLIENT_ID, ZOHO_CLIENT_SECRET, ZOHO_REFRESH_TOKEN,
    ZOHO_ACCOUNTS_URL, ZOHO_API_URL
)

# Configuración de un logger local para el archivo
logger = logging.getLogger("uvicorn")

# ── Cache del access token ────────────────────────────────────────────────────
_token_cache: dict = {"access_token": None, "expires_at": 0.0}


async def _get_access_token() -> str:
    """Obtiene un access token de Zoho vía OAuth2 refresh_token."""
    ahora = time.time()
    if _token_cache["access_token"] and _token_cache["expires_at"] > ahora:
        return _token_cache["access_token"]

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{ZOHO_ACCOUNTS_URL}/oauth/v2/token",
            params={
                "grant_type":    "refresh_token",
                "client_id":     ZOHO_CLIENT_ID,
                "client_secret": ZOHO_CLIENT_SECRET,
                "refresh_token": ZOHO_REFRESH_TOKEN,
            },
            timeout= 12.0
        )

    if resp.status_code != 200:
        raise RuntimeError(f"Error autenticando con Zoho: {resp.text}")

    data = resp.json()
    _token_cache["access_token"] = data["access_token"]
    _token_cache["expires_at"]   = ahora + data.get("expires_in", 3600) - 60

    return _token_cache["access_token"]


# ── Helpers internos ──────────────────────────────────────────────────────────

def _headers(token: str) -> dict:
    return {
        "Authorization": f"Zoho-oauthtoken {token}",
        "Content-Type":  "application/json",
    }


# ── Operaciones públicas ──────────────────────────────────────────────────────

async def buscar_contacto_por_email(email: str) -> dict | None:
    """Busca al socio (Persona) por su email en el módulo Contacts."""
    token = await _get_access_token()

    async with httpx.AsyncClient() as client:
        resp = await client.get(
            f"{ZOHO_API_URL}/crm/v6/Contacts/search",
            headers=_headers(token),
            params={"email": email, "fields": "id,Email,First_Name,Last_Name"},
        )

    if resp.status_code == 204:
        return None

    if resp.status_code != 200:
        raise RuntimeError(f"Error buscando persona en Zoho: {resp.text}")

    contactos = resp.json().get("data", [])
    return contactos[0] if contactos else None


async def crear_contacto(nombre: str, apellido: str, email: str) -> dict:
    """Crea un nuevo Socio (Persona) en el módulo Contacts."""
    token = await _get_access_token()

    payload = {
        "data": [
            {
                "First_Name":  nombre,
                "Last_Name":   apellido,
                "Email":       email,
                "Lead_Source": "Moodle Gym",
            }
        ]
    }

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{ZOHO_API_URL}/crm/v6/Contacts",
            headers=_headers(token),
            json=payload,
        )

    if resp.status_code not in (200, 201):
        raise RuntimeError(f"Error creando persona en Zoho: {resp.text}")

    resultado = resp.json()["data"][0]
    if resultado.get("status") == "error":
        raise RuntimeError(f"Zoho rechazó la creación de la persona: {resultado.get('message')}")

    return resultado


async def crear_matricula(zoho_contacto_id: str, email: str, curso_nombre: str) -> dict:
    """
    Crea un registro en el módulo personalizado 'Matriculas' 
    conectándolo directamente con el ID de la Persona (Socio).
    """
    token = await _get_access_token()

    payload = {
        "data": [
            {
                "Name": curso_nombre,              # Nombre de la matrícula (Nombre del curso)
                "Email": email,                    # Campo Email del módulo Matrículas
                "Inscrito": {                      # Campo Lookup que conecta con la Persona
                    "id": zoho_contacto_id
                }
            }
        ]
    }

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{ZOHO_API_URL}/crm/v6/Matriculas",
            headers=_headers(token),
            json=payload,
        )

    if resp.status_code not in (200, 201):
        raise RuntimeError(f"Error creando registro en Matrículas: {resp.text}")

    resultado = resp.json()["data"][0]
    if resultado.get("status") == "error":
        raise RuntimeError(f"Zoho rechazó la matrícula: {resultado.get('message')}")

    return resultado


async def obtener_matriculas_recientes() -> list:
    """
    Consulta Zoho CRM para traer las matrículas creadas recientemente.
    """
    token = await _get_access_token()
    url = f"{ZOHO_API_URL}/crm/v6/Matriculas"
    
    # Añadimos el parámetro "fields" con campos básicos que todo módulo tiene
    # para que Zoho no rechace la petición 400.
    params = {
        "fields": "id,Name,Created_Time,Email,Inscrito", # <--- Agregamos esto
        "sort_order": "desc",
        "sort_by": "Created_Time",
        "per_page": 10
    }
    
    async with httpx.AsyncClient() as client:
        response = await client.get(url, headers=_headers(token), params=params)
        
        if response.status_code == 200:
            datos = response.json()
            return datos.get("data", [])
        elif response.status_code == 204:
            logger.info("No se encontraron registros en el módulo Matriculas.")
            return []
        else:
            logger.error(f"Error al consultar Matriculas en Zoho: {response.status_code} - {response.text}")
            return []


async def actualizar_estado_matricula(matricula_id: str, estado: str, moodle_user_id: int):
    """
    Actualiza el Estado Moodle y el ID de Usuario Moodle de un registro en Zoho CRM.
    Incluye el parámetro ?trigger=workflow para forzar el disparo automático de correos.
    """
    token = await _get_access_token()
    
    # CLAVE: Usamos v6 según tu arquitectura y añadimos '?trigger=workflow' al final de la URL
    url = f"{ZOHO_API_URL}/crm/v6/Matriculas/{matricula_id}"
    params = {"trigger": "workflow"}
    
    # Recuerda verificar si tus campos usan guiones bajos o espacios en los nombres de API de Zoho
    payload = {
        "data": [
            {
                "Estado_Moodle": estado,  # Cambia a 'Matriculado'
                "ID_Usuario_Moodle": str(moodle_user_id)  # Guarda el ID único de Moodle
            }
        ]
    }
    
    async with httpx.AsyncClient() as client:
        resp = await client.put(url, headers=_headers(token), params=params, json=payload)
        
    if resp.status_code != 200:
        logger.error(f"Error al intentar actualizar la matrícula en Zoho CRM: {resp.text}")
        raise RuntimeError(f"No se pudo actualizar el registro en Zoho CRM: {resp.text}")
        
    resultado = resp.json().get("data", [{}])[0]
    if resultado.get("status") == "success":
        logger.info(f"Registro {matricula_id} actualizado con éxito en Zoho CRM (Workflow Encendido).")
    else:
        logger.error(f"Zoho respondió 200 pero con error interno: {resultado.get('message')}")