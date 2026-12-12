from __future__ import annotations

import os
from pathlib import Path


class Settings:
    app_name: str = os.getenv("APP_NAME", "Pagecraft API")
    environment: str = os.getenv("APP_ENV", "development")
    data_dir: Path = Path(os.getenv("DATA_DIR", "./data/jobs")).resolve()
    frontend_origins: list[str] = [
        item.strip()
        for item in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
        if item.strip()
    ]
    max_files_per_request: int = int(os.getenv("MAX_FILES_PER_REQUEST", "20"))
    max_file_bytes: int = int(os.getenv("MAX_FILE_MB", "30")) * 1024 * 1024
    max_total_bytes: int = int(os.getenv("MAX_TOTAL_MB", "100")) * 1024 * 1024
    max_pages_per_document: int = int(os.getenv("MAX_PAGES_PER_DOCUMENT", "180"))
    job_ttl_hours: int = int(os.getenv("JOB_TTL_HOURS", "8"))
    libreoffice_bin: str = os.getenv("LIBREOFFICE_BIN", "")
    conversion_timeout_seconds: int = int(os.getenv("CONVERSION_TIMEOUT_SECONDS", "90"))


settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)
