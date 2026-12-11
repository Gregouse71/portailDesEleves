from apscheduler.schedulers.base import STATE_PAUSED, STATE_RUNNING, STATE_STOPPED
import time
from unittest.mock import patch

from app.extensions import redis_client
from app.tasks import SCHEDULER_LOCK_KEY, _pas_scheduler
from app.utils.decorators import verrou_redis


class _FakeScheduler:
    def __init__(self):
        self.state = STATE_STOPPED
        self.starts = 0

    @property
    def running(self):
        return self.state != STATE_STOPPED

    def start(self):
        self.state = STATE_RUNNING
        self.starts += 1

    def pause(self):
        self.state = STATE_PAUSED

    def resume(self):
        self.state = STATE_RUNNING


class TestConcurrence:
    def test_verrou_redis(self):
        with verrou_redis("test_simple", timeout=5) as acquis1:
            assert acquis1 is True
            with verrou_redis("test_simple", timeout=5) as acquis2:
                assert acquis2 is False

        with verrou_redis("test_simple", timeout=5) as acquis3:
            assert acquis3 is True

        # L'expiration du TTL avant la sortie du bloc ne doit pas lever d'erreur
        with verrou_redis("test_expire", timeout=0.05) as acquis_court:
            assert acquis_court is True
            time.sleep(0.08)

    def test_election_scheduler_unique_et_bascule(self):
        redis_client.delete(SCHEDULER_LOCK_KEY)
        try:
            workers = [
                (
                    _FakeScheduler(),
                    redis_client.lock(SCHEDULER_LOCK_KEY, timeout=10, thread_local=False),
                )
                for _ in range(5)
            ]

            for sched, lock in workers:
                with patch("app.tasks.scheduler", sched):
                    _pas_scheduler(lock)

            actifs = [s for s, _ in workers if s.state == STATE_RUNNING]
            assert len(actifs) == 1
            assert sum(s.starts for s, _ in workers) == 1

            # Simule la perte du verrou par le worker leader au profit d'un autre worker
            redis_client.set(SCHEDULER_LOCK_KEY, "autre_worker", ex=10)
            leader_sched, leader_lock = next((s, l) for s, l in workers if s.state == STATE_RUNNING)
            with patch("app.tasks.scheduler", leader_sched):
                _pas_scheduler(leader_lock)
            assert leader_sched.state == STATE_PAUSED

            # Une fois le verrou libéré, un worker prend le relais
            redis_client.delete(SCHEDULER_LOCK_KEY)
            suivant_sched, suivant_lock = workers[1]
            with patch("app.tasks.scheduler", suivant_sched):
                _pas_scheduler(suivant_lock)
            assert suivant_sched.state == STATE_RUNNING
        finally:
            redis_client.delete(SCHEDULER_LOCK_KEY)
