"""Configuración central de la aplicación.

Lee las variables del archivo .env (si existe) y las deja disponibles como
constantes. Así el resto del código nunca toca claves directamente.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

# Carga el archivo .env de la carpeta del proyecto (si no existe, no pasa nada).
load_dotenv(BASE_DIR / ".env")

# --- Base de datos ---------------------------------------------------------
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'random_challenges.db'}")

# --- Inteligencia artificial ----------------------------------------------
# Proveedores soportados: "anthropic" u "openai".
AI_PROVIDER = os.getenv("AI_PROVIDER", "anthropic").strip().lower()
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
AI_MODEL = os.getenv("AI_MODEL", "").strip()  # vacío = modelo por defecto del proveedor
AI_TIMEOUT_SECONDS = float(os.getenv("AI_TIMEOUT_SECONDS", "25"))

# --- Fuente online de desafíos ---------------------------------------------
# Por defecto: Bored API (API pública y gratuita, sin clave, de The App Brewery).
ONLINE_CHALLENGES_URL = os.getenv("ONLINE_CHALLENGES_URL", "https://bored-api.appbrewery.com/random")
ONLINE_TIMEOUT_SECONDS = float(os.getenv("ONLINE_TIMEOUT_SECONDS", "8"))
