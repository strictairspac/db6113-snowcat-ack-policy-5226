from time import time

from fastapi import HTTPException
from sqlalchemy import insert, select

from src.constants.job_state import JobState
from src.domain.scenario import CONFIG
from src.models.cases import cases
from src.models.runs import runs
from . import audit
from .scripts import admit_case


def _with_aliases(row):
    entry = dict(row)
    digest = entry.get("script_digest")
    if digest:
        entry["script_checksum"] = digest
        entry["script_sha256"] = digest
        entry["script"] = {
            "digest": digest,
            "sha256": digest,
            "checksum": digest,
            "algorithm": "SHA-256",
        }
    return entry


def query():
    return select(runs, cases.c.title.label("case_title")).join(cases, cases.c.id == runs.c.case_id)


def get(db, run_id):
    run = db.execute(query().where(runs.c.id == run_id)).mappings().first()
    if run is None:
        raise HTTPException(404, "执行批次不存在")
    return _with_aliases(run)


def list_entries(db):
    rows = db.execute(query().order_by(runs.c.id.desc()).limit(100)).mappings()
    return [_with_aliases(row) for row in rows]


def enqueue(db, case_id, parameter, actor):
    if parameter > CONFIG["max_parameter"]:
        raise HTTPException(422, f"参数不能超过 {CONFIG['max_parameter']}")
    _case, _payload, script_digest = admit_case(db, case_id)
    change = db.execute(insert(runs).values(
        case_id=case_id,
        status=JobState.QUEUED,
        parameter=parameter,
        actor=actor,
        script_digest=script_digest,
        created_at=int(time()),
    ))
    run_id = change.inserted_primary_key[0]
    audit.record(db, "enqueue", actor, "run", run_id)
    return get(db, run_id)
