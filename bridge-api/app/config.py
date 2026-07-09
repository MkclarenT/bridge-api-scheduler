import os
from dotenv import load_dotenv

load_dotenv()

# --- Zoho OAuth2 ---
ZOHO_CLIENT_ID     = os.getenv("ZOHO_CLIENT_ID")
ZOHO_CLIENT_SECRET = os.getenv("ZOHO_CLIENT_SECRET")
ZOHO_REFRESH_TOKEN = os.getenv("ZOHO_REFRESH_TOKEN")
ZOHO_ACCOUNTS_URL  = os.getenv("ZOHO_ACCOUNTS_URL", "https://accounts.zoho.com")
ZOHO_API_URL       = os.getenv("ZOHO_API_URL",      "https://www.zohoapis.com")

# --- Moodle (consulta periódica vía Servicios Web REST) ---
MOODLE_URL              = os.getenv("MOODLE_URL")          # ej: https://moodle-production-5ba2.up.railway.app
MOODLE_TOKEN            = os.getenv("MOODLE_TOKEN")        # token generado en "Administrar tokens"
MOODLE_COURSE_IDS       = os.getenv("MOODLE_COURSE_IDS", "")  # ej: "2,3,4" — IDs de cursos a vigilar
MOODLE_POLL_INTERVAL_MIN = int(os.getenv("MOODLE_POLL_INTERVAL_MIN", "5"))  # minutos entre cada consulta

def validar_config():
    """Lanza error al arrancar si faltan variables críticas."""
    requeridas = {
        "ZOHO_CLIENT_ID":     ZOHO_CLIENT_ID,
        "ZOHO_CLIENT_SECRET": ZOHO_CLIENT_SECRET,
        "ZOHO_REFRESH_TOKEN": ZOHO_REFRESH_TOKEN,
        "MOODLE_URL":         MOODLE_URL,
        "MOODLE_TOKEN":       MOODLE_TOKEN,
    }
    faltantes = [k for k, v in requeridas.items() if not v]
    if faltantes:
        raise RuntimeError(
            f"Faltan variables de entorno obligatorias: {', '.join(faltantes)}"
        )
