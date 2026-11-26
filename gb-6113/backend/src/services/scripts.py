from __future__ import annotations

from sqlalchemy import select

from src.models.archives import archives
from src.models.cases import cases
from src.utils.serial import content_digest
from .archives import archive_store, blob_store
from .script_store import ScriptStorageError


def persist_trusted(payload, digest: str):
    """Persist one shared checksum-addressed copy for accepted batches."""
    store = blob_store()
    key = store.key_for(digest)
    store.write_verified(key, payload, digest)
    return key


def admit_case(db, case_id: int):
    """Validate the script source before a batch is accepted.

    Returns the locked case row, payload and checksum.  A shared trusted copy
    is materialized so a later corruption of the archive cannot rewrite the
    script used by an already accepted batch.
    """
    statement = select(cases).where(cases.c.id == case_id)
    if db.dialect.name != "sqlite":
        statement = statement.with_for_update()
    case_row = db.execute(statement).mappings().first()
    if case_row is None:
        from fastapi import HTTPException
        raise HTTPException(404, "资料不存在")

    archive_row = db.execute(
        select(archives).where(archives.c.case_id == case_id)
    ).mappings().first()
    store = archive_store()

    if case_row["payload"] is not None:
        payload = case_row["payload"]
        digest = content_digest(payload)
    else:
        if archive_row is None:
            raise ScriptStorageError("库内原件已移除，但没有归档条目，拒绝接单")
        entry = dict(archive_row)
        expected_digest = case_row.get("script_digest") or entry["digest"]
        try:
            payload, digest = store.read_verified(entry["storage_key"], expected_digest)
        except ScriptStorageError as exc:
            raise ScriptStorageError(f"归档缺失或校验不符，拒绝接单：{exc}") from exc
        if entry.get("digest") and digest != entry["digest"]:
            raise ScriptStorageError("归档条目校验值与剧本实际校验值不符，拒绝接单")

    persist_trusted(payload, digest)
    return dict(case_row), payload, digest


def load_run_script(db, run_row):
    """Load the exact script for a claimed run."""
    expected = run_row.get("script_digest")
    case_row = db.execute(
        select(cases).where(cases.c.id == run_row["case_id"])
    ).mappings().first()
    if case_row is None:
        raise ScriptStorageError("批次关联的剧本目录不存在")

    # The live library copy is authoritative while it is still present.
    if case_row["payload"] is not None:
        payload = case_row["payload"]
        digest = content_digest(payload)
        if expected and digest != expected:
            raise ScriptStorageError("库内剧本与接单时登记的校验值不符")
        persist_trusted(payload, digest)
        return payload, digest, "library"

    trusted = blob_store()
    if expected:
        trusted_key = trusted.key_for(expected)
        try:
            payload, digest = trusted.read_verified(trusted_key, expected)
            return payload, digest, "accepted-copy"
        except ScriptStorageError:
            # Recover below from the archive.  If the archive is also bad, the
            # caller fails the run; admission normally prevents this state.
            pass

    archive_row = db.execute(
        select(archives).where(archives.c.case_id == run_row["case_id"])
    ).mappings().first()
    if archive_row is None:
        raise ScriptStorageError("剧本库内原件已移除且没有归档条目")

    entry = dict(archive_row)
    expected_digest = expected or entry["digest"]
    payload, digest = archive_store().read_verified(entry["storage_key"], expected_digest)
    if digest != entry["digest"]:
        raise ScriptStorageError("归档剧本校验值与归档登记不符")
    persist_trusted(payload, digest)
    return payload, digest, "archive"
