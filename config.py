"""Single place that reads configuration from the environment (and a local
.env file, if present). Nothing else in the app calls os.environ for these.

`get_settings().require()` is the loud startup check: it raises and names every
missing variable, so a misconfigured server fails immediately instead of
sending broken requests to Meta.
"""

from __future__ import annotations

import os

try:
    from dotenv import load_dotenv
    load_dotenv()  # does not override variables already set in the environment
except ImportError:  # dotenv is optional; real env vars still work without it
    pass


class Settings:
    # env var name -> attribute name, for variables that must be present at launch
    REQUIRED = {
        "WHATSAPP_TOKEN": "whatsapp_token",
        "PHONE_NUMBER_ID": "phone_number_id",
        "WABA_ID": "waba_id",
        "APP_SECRET": "app_secret",
        "VERIFY_TOKEN": "verify_token",
    }

    def __init__(self) -> None:
        self.whatsapp_token = os.environ.get("WHATSAPP_TOKEN", "")
        self.phone_number_id = os.environ.get("PHONE_NUMBER_ID", "")
        self.waba_id = os.environ.get("WABA_ID", "")
        self.app_secret = os.environ.get("APP_SECRET", "")
        self.verify_token = os.environ.get("VERIFY_TOKEN", "")
        self.graph_api_version = os.environ.get("GRAPH_API_VERSION", "v23.0")
        # infrastructure (not WhatsApp credentials)
        self.database_url = os.environ.get("DATABASE_URL", "sqlite:///acta.db")
        self.media_dir = os.environ.get("MEDIA_DIR", "media")

    def require(self) -> "Settings":
        missing = [env for env, attr in self.REQUIRED.items() if not getattr(self, attr)]
        if missing:
            raise RuntimeError(
                "Missing required environment variable(s): "
                + ", ".join(missing)
                + ". Copy .env.example to .env and fill in the values."
            )
        return self


def get_settings() -> Settings:
    return Settings()
