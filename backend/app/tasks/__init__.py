import atexit
import time
from apscheduler.schedulers.base import STATE_PAUSED
import redis

from ..extensions import redis_client, scheduler, socketio
from . import task_echecs, task_sondage  # noqa: F401

SCHEDULER_LOCK_KEY = "lock:scheduler"
SCHEDULER_LOCK_TTL = 60


def _pas_scheduler(lock):
    """Exécute un cycle d'élection ou de renouvellement du scheduler unique via Redis."""
    try:
        if not scheduler.running:
            if lock.acquire(blocking=False):
                scheduler.start()
        elif scheduler.state == STATE_PAUSED:
            if lock.acquire(blocking=False):
                scheduler.resume()
        else:
            lock.reacquire()
    except redis.exceptions.LockError:
        lock.local.token = None
        if scheduler.running and scheduler.state != STATE_PAUSED:
            scheduler.pause()
    except redis.exceptions.RedisError:
        pass


def _maintenir_scheduler():
    lock = redis_client.lock(SCHEDULER_LOCK_KEY, timeout=SCHEDULER_LOCK_TTL, thread_local=False)

    def _liberer():
        try:
            if lock.owned():
                lock.release()
        except redis.exceptions.RedisError:
            pass

    atexit.register(_liberer)

    while True:
        _pas_scheduler(lock)
        time.sleep(SCHEDULER_LOCK_TTL // 3)


def demarrer_scheduler():
    """Garantit qu'un seul worker démarre et maintient le scheduler actif via Redis."""
    socketio.start_background_task(_maintenir_scheduler)
