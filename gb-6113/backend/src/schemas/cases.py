from pydantic import BaseModel, Field, field_validator

from src.schemas.archives import ArchiveEntry
from src.utils.serial import canonical_json


class CaseInput(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=420)
    payload: dict

    @field_validator("title")
    @classmethod
    def check_title(cls, title):
        if len(title.strip()) < 2:
            raise ValueError("请输入至少两个字符的名称")
        return title.strip()

    @field_validator("payload")
    @classmethod
    def check_size(cls, payload):
        if len(canonical_json(payload)) > 750_000:
            raise ValueError("样本数据不能超过 750 KB")
        return payload


class CaseEntry(BaseModel):
    id: int
    code: str
    title: str
    description: str
    payload: dict | None = None
    created_by: str
    script_digest: str | None = None
    checksum: str | None = None
    sha256: str | None = None
    archived_at: int | None = None
    archived: bool = False
    archive_status: str | None = None
    archive: ArchiveEntry | None = None
