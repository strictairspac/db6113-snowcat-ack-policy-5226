import logging
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import insert, select

from src.domain import scenario
from src.models.archives import archives
from src.models.cases import cases
from src.utils.serial import content_digest
from . import archives as archive_service
from .audit import record

logger = logging.getLogger(__name__)


def _with_archive(db, entry):
    if entry is None:
        return None
    result = dict(entry)
    archive = archive_service.get_for_case(db, result["id"])
    result["archive"] = archive
    result["archived"] = result.get("archived_at") is not None or (
        archive is not None and archive.get("status") == "archived"
    )
    result["archive_status"] = archive.get("status") if archive else None
    if not result.get("script_digest") and archive:
        result["script_digest"] = archive.get("digest")
    result["checksum"] = result.get("script_digest")
    result["sha256"] = result.get("script_digest")
    return result


def get(db, case_id):
    entry = db.execute(select(cases).where(cases.c.id == case_id)).mappings().first()
    if entry is None:
        raise HTTPException(404, "资料不存在")
    return _with_archive(db, entry)


def list_entries(db):
    rows = db.execute(select(cases).order_by(cases.c.id.desc()).limit(100)).mappings().all()
    archive_rows = db.execute(select(archives)).mappings().all()
    by_case = {row["case_id"]: archive_service.serialize(row) for row in archive_rows}
    entries = []
    for row in rows:
        entry = dict(row)
        archive = by_case.get(entry["id"])
        entry["archive"] = archive
        entry["archived"] = entry.get("archived_at") is not None or (
            archive is not None and archive.get("status") == "archived"
        )
        entry["archive_status"] = archive.get("status") if archive else None
        if not entry.get("script_digest") and archive:
            entry["script_digest"] = archive.get("digest")
        entry["checksum"] = entry.get("script_digest")
        entry["sha256"] = entry.get("script_digest")
        entries.append(entry)
    return entries


def archive_case(db, case_id: int, actor: str = "operator", **kwargs):
    """Convenience wrapper for callers that keep case operations together."""
    return archive_service.archive_case_in_tx(db, case_id, actor, **kwargs)


def create(db, data, actor):
    validator = getattr(scenario, "validate", None)
    if validator is not None:
        try:
            validator(data.payload)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    payload = data.model_dump()
    payload["script_digest"] = content_digest(data.payload)
    change = db.execute(insert(cases).values(
        **payload,
        code=f"CASE-{uuid4().hex[:12].upper()}",
        created_by=actor,
    ))
    case_id = change.inserted_primary_key[0]
    record(db, "create_case", actor, "case", case_id)
    return get(db, case_id)
