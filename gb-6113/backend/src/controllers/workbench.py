from fastapi import HTTPException
from redis.exceptions import RedisError

from src.config.resources import cache, engine
from src.services import archives, cases, runs, reviews
from src.services.script_store import ScriptStorageError


def new_case(data, user):
    with engine.begin() as db:
        return cases.create(db, data, user["username"])


def new_run(case_id, data, user):
    try:
        with engine.begin() as db:
            run = runs.enqueue(db, case_id, data.parameter, user["username"])
    except ScriptStorageError as exc:
        raise HTTPException(409, str(exc) or "剧本归档不可用，拒绝接单") from exc
    try:
        cache.lpush("workbench:wake", str(run["id"]))
        cache.ltrim("workbench:wake", 0, 99)
    except RedisError:
        # The database holds the durable queue. The worker also polls it.
        pass
    return run


def archive_case(case_id, user):
    try:
        return archives.archive_case(case_id, user["username"])
    except ScriptStorageError as exc:
        raise HTTPException(409, str(exc) or "归档副本缺失或校验不符") from exc


def new_review(run_id, data, user):
    with engine.begin() as db:
        return reviews.sign(db, run_id, data, user["username"])
