from .. import scheduler
from app.services.services_sondages import sondage_suivant
from app.utils.constantes import PARIS


@scheduler.task("cron", id="task_sondage", day="*", hour="4", timezone=PARIS)
def task_sondage():
    """
    Appelée chaque jour à 4h pour passer au sondage suivant.
    """
    with scheduler.app.app_context():
        sondage_suivant()
