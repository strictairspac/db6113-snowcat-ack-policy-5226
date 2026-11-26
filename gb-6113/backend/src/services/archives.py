from __future__ import annotations

import logging
from time import time
from typing import Any

from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from src.config import settings
from src.constants.archive_state import ArchiveState
from src.models.archives import archives
from src.models.cases import cases
from src.utils.serial import content_digest
from . import audit
from .script_store import ScriptStorageError, VerifiedJsonStore

logger = logging.getLogger(__name__)


def archive_store() -> VerifiedJsonStore:
    return VerifiedJsonStore(settings.ARCHIVE_DIR)


def blob_store() -> VerifiedJsonStore:
    return VerifiedJsonStore(settings.SCRIPT_BLOB_DIR)


def query():
    return select(archives).order_by(archives.c.id.desc())


def serialize(row: Any, *, verify: bool = False, store: VerifiedJsonStore | None = None) -> dict:
    entry = dict(row)
    store = store or archive_store()
    digest = entry.get("digest") or entry.get("script_digest")
    entry["digest"] = digest
    entry["script_digest"] = digest
    entry["checksum"] = digest
    entry["sha256"] = digest
    entry["script_sha256"] = digest
    entry["algorithm"] = "sha-256"
    entry["checksum_value"] = f"sha256:{digest}" if digest else None
    storage_key = entry.get("storage_key")
    if storage_key:
        path = store.root / storage_key
        absolute = str(path)
        entry["storage_path"] = absolute
        entry["path"] = absolute
        entry["file_path"] = absolute
        try:
            entry["uri"] = path.resolve().as_uri()
        except Exception:
            entry["uri"] = None
    if verify and digest and storage_key:
        entry["verified"] = store.exists_and_matches(storage_key, digest)
    else:
        entry["verified"] = entry.get("status") == ArchiveState.ARCHIVED
    entry["state"] = entry.get("status")
    entry["archived"] = entry.get("status") == ArchiveState.ARCHIVED
    return entry


def get(db, archive_id: int):
    row = db.execute(select(archives).where(archives.c.id == archive_id)).mappings().first()
    if row is None:
        return None
    return serialize(row)


def get_for_case(db, case_id: int, *, for_update: bool = False):
    statement = select(archives).where(archives.c.case_id == case_id)
    if for_update and db.dialect.name != "sqlite":
        statement = statement.with_for_update()
    row = db.execute(statement).mappings().first()
    return serialize(row) if row is not None else None


def list_entries(db, limit: int = 100, *, verify: bool = False):
    store = archive_store()
    rows = db.execute(query().limit(limit)).mappings()
    return [serialize(row, verify=verify, store=store) for row in rows]


def _lock_case(db, case_id: int):
    statement = select(cases).where(cases.c.id == case_id)
    if db.dialect.name != "sqlite":
        statement = statement.with_for_update()
    row = db.execute(statement).mappings().first()
    if row is None:
        from fastapi import HTTPException
        raise HTTPException(404, "资料不存在")
    return row


def _lock_archive_row(db, archive_id: int):
    statement = select(archives).where(archives.c.id == archive_id)
    if db.dialect.name != "sqlite":
        statement = statement.with_for_update()
    return db.execute(statement).mappings().first()


def _source_from_row(case_row, archive_row, store: VerifiedJsonStore):
    """Return the trusted source payload, preferring the live library original."""
    if case_row["payload"] is not None:
        payload = case_row["payload"]
        return payload, content_digest(payload), "library"

    if archive_row is None:
        raise ScriptStorageError("库内原件已移除，但没有归档条目")

    entry = dict(archive_row)
    expected_digest = case_row.get("script_digest") or entry["digest"]
    payload, digest = store.read_verified(entry["storage_key"], expected_digest)
    if entry.get("digest") and digest != entry["digest"]:
        raise ScriptStorageError("归档剧本校验值与登记值不符")
    return payload, digest, "archive"


def _create_or_update_ledger(db, case_id: int, digest: str, storage_key: str, now: int):
    is_sqlite = db.dialect.name == "sqlite"
    statement = select(archives).where(archives.c.case_id == case_id)
    if not is_sqlite:
        statement = statement.with_for_update()
    row = db.execute(statement).mappings().first()

    if row is not None:
        archive_id = row["id"]
        db.execute(update(archives).where(archives.c.id == archive_id).values(
            digest=digest,
            storage_key=storage_key,
            status=ArchiveState.ARCHIVING,
            attempts=archives.c.attempts + 1,
            last_error=None,
            updated_at=now,
        ))
        return archive_id, False

    try:
        with db.begin_nested():
            change = db.execute(insert(archives).values(
                case_id=case_id,
                digest=digest,
                storage_key=storage_key,
                status=ArchiveState.ARCHIVING,
                attempts=1,
                created_at=now,
                updated_at=now,
            ))
            archive_id = change.inserted_primary_key[0]
        return archive_id, True
    except IntegrityError:
        # A concurrent retry won the unique case_id insertion.  The savepoint
        # rollback keeps the caller's transaction usable.
        row = db.execute(statement).mappings().first()
        if row is None:
            raise
        archive_id = row["id"]
        db.execute(update(archives).where(archives.c.id == archive_id).values(
            digest=digest,
            storage_key=storage_key,
            status=ArchiveState.ARCHIVING,
            attempts=archives.c.attempts + 1,
            last_error=None,
            updated_at=now,
        ))
        return archive_id, False


def prepare_archive(db, case_id: int, store: VerifiedJsonStore | None = None):
    """Resolve source and create/reuse the single ledger entry.

    This function performs no destructive operation.  It is safe for recovery
    callers that already manage a transaction.
    """
    store = store or archive_store()
    now = int(time())
    case_row = _lock_case(db, case_id)
    archive_row = db.execute(
        select(archives).where(archives.c.case_id == case_id)
    ).mappings().first()

    payload, digest, source = _source_from_row(case_row, archive_row, store)
    storage_key = store.key_for(digest, f"cases/{case_id}")

    archive_id, created = _create_or_update_ledger(db, case_id, digest, storage_key, now)

    return {
        "archive_id": archive_id,
        "case_id": case_id,
        "payload": payload,
        "digest": digest,
        "storage_key": storage_key,
        "source": source,
        "created": created,
    }


def mark_failure(archive_id: int, message: str):
    # Imported here to keep this module usable with caller-supplied engines in
    # unit tests that never import the global FastAPI resources.
    from src.config.resources import engine

    bounded = (message or "归档失败")[:300]
    with engine.begin() as db:
        db.execute(update(archives).where(archives.c.id == archive_id).values(
            status=ArchiveState.FAILED,
            last_error=bounded,
            updated_at=int(time()),
        ))


def archive_case_managed(case_id: int, actor: str = "operator", *,
                         store: VerifiedJsonStore | None = None,
                         trusted_store: VerifiedJsonStore | None = None):
    """Archive one case idempotently.

    The ledger row is keyed uniquely by case_id.  Retries therefore update the
    same row instead of adding another archive entry.
    """
    from src.config.resources import engine

    store = store or archive_store()
    trusted_store = trusted_store or blob_store()

    with engine.begin() as db:
        prepared = prepare_archive(db, case_id, store)
        archive_id = prepared["archive_id"]
        payload = prepared["payload"]
        digest = prepared["digest"]
        storage_key = prepared["storage_key"]

    try:
        # Write temp file, fsync, atomically rename and read back.  Only after
        # this returns may the database original be removed.
        store.write_verified(storage_key, payload, digest)
        # A shared content-addressed execution pool protects batches accepted
        # before archival from later bit-rot in the archive copy.  It is keyed
        # by checksum, never by run/batch id.
        trusted_store.write_verified(trusted_store.key_for(digest), payload, digest)
        verified_payload, verified_digest = store.read_verified(storage_key, digest)
        if verified_digest != digest or content_digest(verified_payload) != digest:
            raise ScriptStorageError("归档读回核对失败")
    except Exception as exc:
        logger.exception("Archive %s failed", archive_id)
        try:
            mark_failure(archive_id, str(exc))
        except Exception:
            logger.exception("Could not persist archive failure state")
        raise

    now = int(time())
    with engine.begin() as db:
        case_row = _lock_case(db, case_id)
        archive_row = _lock_archive_row(db, archive_id)
        if archive_row is None:
            raise ScriptStorageError("归档条目在完成前消失")

        # One final read immediately before deleting the live JSON.
        final_payload, final_digest = store.read_verified(storage_key, digest)
        if final_digest != digest or content_digest(final_payload) != digest:
            raise ScriptStorageError("归档最终核对不符，未移除库内原件")

        if case_row["payload"] is not None:
            live_digest = content_digest(case_row["payload"])
            if live_digest != digest:
                raise ScriptStorageError("库内剧本在校验期间发生变化")
            db.execute(update(cases).where(cases.c.id == case_id).values(
                payload=None,
                script_digest=digest,
                archived_at=now,
            ))

        db.execute(update(archives).where(archives.c.id == archive_id).values(
            digest=digest,
            storage_key=storage_key,
            status=ArchiveState.ARCHIVED,
            size=len(store.root.joinpath(storage_key).read_bytes()) if (store.root / storage_key).exists() else None,
            last_error=None,
            archived_at=archive_row["archived_at"] or now,
            updated_at=now,
        ))
        audit.record(db, "archive_case", actor, "case", case_id)
        result = get(db, archive_id)

    return result


def archive_case_in_tx(db, case_id: int, actor: str = "operator", *,
                       store: VerifiedJsonStore | None = None,
                       trusted_store: VerifiedJsonStore | None = None):
    """Conventional service entry point for callers that own a transaction."""
    store = store or archive_store()
    trusted_store = trusted_store or blob_store()
    prepared = prepare_archive(db, case_id, store)
    archive_id = prepared["archive_id"]
    payload = prepared["payload"]
    digest = prepared["digest"]
    storage_key = prepared["storage_key"]

    store.write_verified(storage_key, payload, digest)
    trusted_store.write_verified(trusted_store.key_for(digest), payload, digest)
    store.read_verified(storage_key, digest)

    now = int(time())
    case_row = _lock_case(db, case_id)
    archive_row = _lock_archive_row(db, archive_id)
    if archive_row is None:
        raise ScriptStorageError("归档条目在完成前消失")
    final_payload, final_digest = store.read_verified(storage_key, digest)
    if final_digest != digest or content_digest(final_payload) != digest:
        raise ScriptStorageError("归档最终核对不符，未移除库内原件")
    if case_row["payload"] is not None:
        if content_digest(case_row["payload"]) != digest:
            raise ScriptStorageError("库内剧本在校验期间发生变化")
        db.execute(update(cases).where(cases.c.id == case_id).values(
            payload=None, script_digest=digest, archived_at=now,
        ))
    size = None
    path = store.root / storage_key
    if path.exists():
        size = len(path.read_bytes())
    db.execute(update(archives).where(archives.c.id == archive_id).values(
        digest=digest,
        storage_key=storage_key,
        status=ArchiveState.ARCHIVED,
        size=size,
        last_error=None,
        archived_at=archive_row["archived_at"] or now,
        updated_at=now,
    ))
    audit.record(db, "archive_case", actor, "case", case_id)
    return get(db, archive_id)


def archive_case(db=None, case_id=None, actor: str = "operator", **kwargs):
    """Flexible archive entry point.

    Production code calls the managed form ``archive_case(case_id, actor)`` so
    an interrupted attempt can persist its retry state.  Tests and existing
    service conventions may call ``archive_case(db, case_id, actor)``; that
    form uses the caller's transaction.
    """
    store = kwargs.get("store")
    trusted_store = kwargs.get("trusted_store")
    if db is not None and hasattr(db, "execute"):
        if case_id is None:
            raise TypeError("archive_case(db, case_id, actor) requires case_id")
        return archive_case_in_tx(
            db, int(case_id), actor, store=store, trusted_store=trusted_store
        )

    actual_case_id = db if isinstance(db, int) else case_id
    actual_actor = case_id if isinstance(case_id, str) else actor
    if actual_case_id is None:
        raise TypeError("archive_case requires case_id")
    return archive_case_managed(
        int(actual_case_id), str(actual_actor), store=store, trusted_store=trusted_store
    )
