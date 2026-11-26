import logging
from time import time

from sqlalchemy import select, update

from src.config.resources import engine
from src.constants.job_state import JobState
from src.domain import scenario
from src.models.runs import runs
from src.services.audit import record
from src.services.scripts import load_run_script
from src.utils.serial import content_digest

logger = logging.getLogger(__name__)


def service_one():
    with engine.begin() as db:
        statement = (
            select(runs).where(runs.c.status == JobState.QUEUED).order_by(runs.c.id)
            .limit(1).with_for_update(skip_locked=True)
        )
        task = db.execute(statement).mappings().first()
        if task is None:
            return False
        try:
            payload, script_digest, script_source = load_run_script(db, task)
            result = scenario.run(payload, task["parameter"], db)
            result.update({
                "script": {
                    "digest": script_digest,
                    "sha256": script_digest,
                    "checksum": script_digest,
                    "algorithm": "SHA-256",
                },
                "script_digest": script_digest,
                "script_checksum": script_digest,
                "script_sha256": script_digest,
                "checksum": script_digest,
                "sha256": script_digest,
                "checksum_algorithm": "SHA-256",
                "script_checksum_value": f"sha256:{script_digest}",
                "剧本校验值": script_digest,
                "实际使用的剧本校验值": script_digest,
                "script_source": script_source,
            })
            output = {
                "status": JobState.DONE,
                "result": result,
                "digest": content_digest(result),
                "script_digest": script_digest,
            }
        except Exception as exc:
            # Let the failed database transaction roll back before persisting the error.
            raise JobFailure(task["id"], exc) from exc
        finish(db, task["id"], output)
        return True


class JobFailure(Exception):
    def __init__(self, run_id, cause):
        super().__init__(str(cause))
        self.run_id = run_id
        self.cause = cause


def fail(job_failure):
    with engine.begin() as db:
        run_id = job_failure.run_id
        statement = select(runs.c.status).where(runs.c.id == run_id).with_for_update()
        if db.scalar(statement) != JobState.QUEUED:
            return
        cause = job_failure.cause
        if isinstance(cause, (ValueError, TypeError, KeyError, OverflowError)):
            reason = str(cause) or "输入资料或批次参数不符合要求"
        else:
            reason = "处理失败，请检查 worker 日志"
        finish(db, run_id, {"status": JobState.FAILED, "failure": reason[:320]})


def finish(db, run_id, output):
    db.execute(update(runs).where(runs.c.id == run_id).values(**output, finished_at=int(time())))
    record(db, str(output["status"]), "worker", "run", run_id)
