"""arq worker settings.

Run with: ``arq app.workers.main.WorkerSettings`` (from the ``backend`` directory).
Uses the same env vars as the API; see root ``.env.example``.
"""

from arq.connections import RedisSettings

from app.core.config import get_settings
from app.workers import tasks


class WorkerSettings:
    functions = [tasks.ping, tasks.check_database, tasks.run_workflow, tasks.resume_workflow]
    on_startup = tasks.startup
    on_shutdown = tasks.shutdown
    max_jobs = 10
    job_timeout = 600  # agent runs can be long
    # Failed jobs retry with backoff; each retry resumes from the Postgres
    # checkpoint (see tasks.MAX_JOB_TRIES for the failure-marking contract).
    max_tries = tasks.MAX_JOB_TRIES
    health_check_interval = 30
    redis_settings: RedisSettings  # assigned below from env config (no hardcoded secrets)


# arq reads WorkerSettings attributes at class level, so wire the Redis
# connection eagerly from our env config.
WorkerSettings.redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
