from pydantic import BaseModel


class ArchiveEntry(BaseModel):
    id: int
    case_id: int
    status: str
    state: str | None = None
    archived: bool = False
    digest: str
    script_digest: str
    checksum: str | None = None
    sha256: str | None = None
    script_sha256: str | None = None
    checksum_value: str | None = None
    algorithm: str = "sha-256"
    storage_key: str
    storage_path: str | None = None
    path: str | None = None
    file_path: str | None = None
    uri: str | None = None
    attempts: int = 1
    size: int | None = None
    last_error: str | None = None
    verified: bool = False
    created_at: int
    updated_at: int
    archived_at: int | None = None
