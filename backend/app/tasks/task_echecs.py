from .. import scheduler
from app.services.services_echecs import appliquer_inactivite_rd
from app.utils.constantes import PARIS


@scheduler.task("cron", id="task_echecs_rd", day="*", hour="0", timezone=PARIS)
def task_echecs_rd():
    """
    Appelée chaque jour à minuit pour augmenter le RD des joueurs inactifs aux échecs.
    """
    with scheduler.app.app_context():
        appliquer_inactivite_rd()
