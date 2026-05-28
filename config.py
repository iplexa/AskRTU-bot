from __future__ import annotations

from typing import Optional
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class TeacherStub:
    def __init__(self, dir_id: str, name: str, department: str, user_id: Optional[int] = None):
        self.dir_id = dir_id
        self.name = name
        self.department = department
        self.user_id = user_id  # Max user_id, если известен


TEACHERS: list[TeacherStub] = [
    TeacherStub("t001", "Иванов Иван Иванович", "Кафедра информатики и ВТ"),
    TeacherStub("t002", "Петрова Мария Сергеевна", "Кафедра математики"),
    TeacherStub("t003", "Сидоров Алексей Николаевич", "Кафедра физики"),
    TeacherStub("t004", "Козлова Анна Дмитриевна", "Кафедра иностранных языков"),
    TeacherStub("t005", "Новиков Дмитрий Павлович", "Кафедра экономики"),
]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    MAX_BOT_TOKEN: str = Field(..., description="Токен бота Max")
    BOT_USERNAME: str = Field(..., description="Username бота (для OpenAppButton web_app)")
    WEBHOOK_SECRET: str = Field(..., description="Секрет для проверки вебхука")
    MINIAPP_BASE_URL: str = Field(..., description="HTTPS URL мини-приложения")
    ENVIRONMENT: str = Field("production", description="Runtime environment name")

    DATABASE_URL: str = Field("postgresql+asyncpg://askretu:askretu@localhost:5432/askretu", description="URL БД")

    DOCS_VERSION: str = "1.0"
    TERMS_URL: str = ""
    PRIVACY_URL: str = ""

    @model_validator(mode="after")
    def _fill_doc_urls(self) -> "Settings":
        base = self.MINIAPP_BASE_URL.rstrip("/")
        if not self.TERMS_URL or "example.com" in self.TERMS_URL:
            self.TERMS_URL = f"{base}/terms"
        if not self.PRIVACY_URL or "example.com" in self.PRIVACY_URL:
            self.PRIVACY_URL = f"{base}/privacy"
        return self

    # Max user_id пользователей с ролью модератора (через запятую)
    MODERATOR_USER_IDS: str = Field("", description="Comma-separated Max user_ids модераторов")

    # Max user_id администраторов (через запятую)
    ADMIN_USER_IDS: str = Field("", description="Comma-separated Max user_ids администраторов")

    # Допустимое устаревание initData (секунды)
    INIT_DATA_MAX_AGE_SEC: int = 3600

    # Секрет для /admin панели; пустая строка — панель отключена
    ADMIN_SECRET: str = Field("", description="Secret for /admin panel (empty = disabled)")

    @property
    def moderator_ids(self) -> set[int]:
        if not self.MODERATOR_USER_IDS:
            return set()
        return {int(x.strip()) for x in self.MODERATOR_USER_IDS.split(",") if x.strip()}

    @property
    def admin_ids(self) -> set[int]:
        if not self.ADMIN_USER_IDS:
            return set()
        return {int(x.strip()) for x in self.ADMIN_USER_IDS.split(",") if x.strip()}


settings = Settings()
