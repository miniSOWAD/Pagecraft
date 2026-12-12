from __future__ import annotations

import os
from pathlib import Path


def _csv_env(name: str, default: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


class Settings:
    app_name: str = os.getenv("APP_NAME", "Pagecraft API")
    environment: str = os.getenv("APP_ENV", "development").lower()

    # Local disk is used only for development. Production on FastAPI Cloud must
    # use shared S3-compatible object storage so sessions survive scale-to-zero
    # and requests handled by different replicas.
    storage_backend: str = os.getenv("STORAGE_BACKEND", "local").lower()
    data_dir: Path = Path(os.getenv("DATA_DIR", "./data/jobs")).resolve()
    temp_dir: Path = Path(os.getenv("TEMP_DIR", "/tmp/pagecraft")).resolve()
    object_key_prefix: str = os.getenv("OBJECT_KEY_PREFIX", "pagecraft/workspaces").strip("/")

    s3_endpoint_url: str = os.getenv("AWS_ENDPOINT_URL_S3", "").strip()
    s3_access_key_id: str = os.getenv("AWS_ACCESS_KEY_ID", "").strip()
    s3_secret_access_key: str = os.getenv("AWS_SECRET_ACCESS_KEY", "").strip()
    s3_region: str = os.getenv("AWS_REGION", "us-east-2").strip()
    s3_bucket: str = os.getenv("S3_BUCKET_NAME", "").strip()

    frontend_origins: list[str] = _csv_env(
        "CORS_ORIGINS", "http://localhost:3000"
    )

    # Conservative limits for FastAPI Cloud Hobby's 0.1 CPU / 500 MiB replica.
    max_files_per_request: int = int(os.getenv("MAX_FILES_PER_REQUEST", "10"))
    max_file_bytes: int = int(os.getenv("MAX_FILE_MB", "15")) * 1024 * 1024
    max_total_bytes: int = int(os.getenv("MAX_TOTAL_MB", "40")) * 1024 * 1024
    max_pages_per_document: int = int(os.getenv("MAX_PAGES_PER_DOCUMENT", "100"))
    job_ttl_minutes: int = int(os.getenv("JOB_TTL_MINUTES", "120"))
    conversion_timeout_seconds: int = int(os.getenv("CONVERSION_TIMEOUT_SECONDS", "60"))
    libreoffice_bin: str = os.getenv("LIBREOFFICE_BIN", "")

    # The maintenance endpoint is disabled unless a strong secret is configured.
    cleanup_token: str = os.getenv("CLEANUP_TOKEN", "")


settings = Settings()

# Create only local development directories. The production object-storage path
# does not depend on a persistent application filesystem.
if settings.storage_backend == "local":
    settings.data_dir.mkdir(parents=True, exist_ok=True)
settings.temp_dir.mkdir(parents=True, exist_ok=True)
