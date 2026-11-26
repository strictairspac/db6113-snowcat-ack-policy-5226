from enum import StrEnum


class ArchiveState(StrEnum):
    ARCHIVING = "archiving"
    ARCHIVED = "archived"
    FAILED = "failed"
