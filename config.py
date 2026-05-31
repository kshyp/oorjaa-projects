"""Configuration loader for Oorjaa Projects WhatsApp Concierge."""

import os
from dotenv import load_dotenv

# Load .env file if present
load_dotenv()

# Flask
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-me")
FLASK_ENV = os.environ.get("FLASK_ENV", "development")
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "oorjaa-admin-2026")

# Meta WhatsApp Cloud API
WA_PHONE_NUMBER_ID = os.environ.get("WA_PHONE_NUMBER_ID")
WA_ACCESS_TOKEN = os.environ.get("WA_ACCESS_TOKEN")
WEBHOOK_VERIFY_TOKEN = os.environ.get("WEBHOOK_VERIFY_TOKEN")

# Anthropic / Claude (primary LLM)
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY")

# Moonshot AI (fallback — used if Claude fails)
MOONSHOT_API_KEY = os.environ.get("MOONSHOT_API_KEY")
MOONSHOT_MODEL = os.environ.get("MOONSHOT_MODEL", "kimi-k2-202501")
MOONSHOT_BASE_URL = os.environ.get("MOONSHOT_BASE_URL", "https://api.moonshot.cn/v1")

# Pipedrive
PIPEDRIVE_API_TOKEN = os.environ.get("PIPEDRIVE_API_TOKEN")
PIPEDRIVE_PIPELINE_ID = os.environ.get("PIPEDRIVE_PIPELINE_ID")
PIPEDRIVE_STAGE_NEW_LEAD = os.environ.get("PIPEDRIVE_STAGE_NEW_LEAD")
PIPEDRIVE_STAGE_QUALIFIED = os.environ.get("PIPEDRIVE_STAGE_QUALIFIED")
PIPEDRIVE_STAGE_WARM = os.environ.get("PIPEDRIVE_STAGE_WARM")
PIPEDRIVE_STAGE_CLOSED_WON = os.environ.get("PIPEDRIVE_STAGE_CLOSED_WON")
PIPEDRIVE_STAGE_CLOSED_LOST = os.environ.get("PIPEDRIVE_STAGE_CLOSED_LOST")
PIPEDRIVE_DEFAULT_OWNER_ID = os.environ.get("PIPEDRIVE_DEFAULT_OWNER_ID")

# Cloudflare R2 (stubbed for now)
R2_ACCOUNT_ID = os.environ.get("R2_ACCOUNT_ID")
R2_ACCESS_KEY_ID = os.environ.get("R2_ACCESS_KEY_ID")
R2_SECRET_ACCESS_KEY = os.environ.get("R2_SECRET_ACCESS_KEY")
R2_BUCKET_NAME = os.environ.get("R2_BUCKET_NAME", "oorjaa-media")
R2_PUBLIC_URL = os.environ.get("R2_PUBLIC_URL")

# Google Drive (for PDF proxy and media)
GOOGLE_DRIVE_API_KEY = os.environ.get("GOOGLE_DRIVE_API_KEY")

# Oorjaa Brand Config
BRAND_NAME = os.environ.get("BRAND_NAME", "Oorjaa")
BRAND_VERTICAL = os.environ.get("BRAND_VERTICAL", "lighting_design_projects")
STUDIO_PHONE = os.environ.get("STUDIO_PHONE", "+91-80-1234-5678")
STUDIO_EMAIL = os.environ.get("STUDIO_EMAIL", "studio@oorjaa.in")


def _require(key: str, value: str | None) -> str:
    if not value:
        raise RuntimeError(f"Missing required environment variable: {key}")
    return value


def validate():
    """Fail fast on missing critical configuration."""
    _require("WA_PHONE_NUMBER_ID", WA_PHONE_NUMBER_ID)
    _require("WA_ACCESS_TOKEN", WA_ACCESS_TOKEN)
    _require("WEBHOOK_VERIFY_TOKEN", WEBHOOK_VERIFY_TOKEN)
    _require("ANTHROPIC_API_KEY", ANTHROPIC_API_KEY)
