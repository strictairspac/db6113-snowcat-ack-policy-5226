from redis import Redis
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from .settings import DATABASE_URL, REDIS_URL

if DATABASE_URL.startswith("sqlite"):
    connect_args = {"timeout": 30, "check_same_thread": False}
    engine_kwargs = {"connect_args": connect_args, "pool_pre_ping": True}
    if ":memory:" in DATABASE_URL:
        engine_kwargs["poolclass"] = StaticPool
else:
    engine_kwargs = {"pool_pre_ping": True}

engine = create_engine(DATABASE_URL, **engine_kwargs)
cache = Redis.from_url(REDIS_URL, socket_connect_timeout=2, socket_timeout=3)
