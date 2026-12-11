# decorators.py
# Contient les decorateurs personnalises pour s'assurer que les permissions sont respectees

from contextlib import contextmanager
from functools import wraps
from flask import jsonify, abort
from flask_login import current_user
import redis

from app.extensions import redis_client
from app.services.services_login import has_permission
from app.models.models_associations import AssociationMandat
from app.services.services_associations import is_admin_asso
from app.services.services_global import get_global_var

# a utiliser en plus de @login_required, on ne verifie pas ici l'authentification
# le superutilisateur a tous les droits


def superutilisateur_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if current_user.is_authenticated and current_user.est_superutilisateur:
            return f(*args, **kwargs)
        else:
            return jsonify({"message": "Vous devez etre un superutilisateur pour effectuer cette action"}), 403

    return decorated_function


def est_membre_de_asso(f=None, mandat=False, actuel=False, admin=False):
    """
    L'id de l'asso doit apparaitre dans l'URL sous le nom *association_id*

    L'utilisateur doit être membre de l'asso pour réaliser cette action.

    Si *mandat* == True, l'utilisateur doit aussi être membre du mandat cible
    (dont l'id apparaît dans l'URL), ou du mandat actuel de l'association,
    ou admin de l'association, ou superutilisateur.
    Dans ce cas l'id du mandat doit apparaitre dans l'URL sous le nom *mandat_id*

    Si *actuel* == True, l'utilisateur doit être un membre du mandat actuel
    de l'association, ou admin de l'association, ou superutilisateur.

    Si *admin* == True, l'utilisateur doit etre admin de l'asso ou superutilisateur.
    """
    if f is None:

        def decorator(func):
            return est_membre_de_asso(func, mandat=mandat, actuel=actuel, admin=admin)

        return decorator

    @wraps(f)
    def decorated_function(*args, **kwargs):
        association_id = kwargs.get("association_id")
        if association_id is None:
            return jsonify({"message": "l'URL doit contenir l'id de l'association."}), 400

        if not current_user.is_authenticated:
            return jsonify({"message": "Authentification requise"}), 401

        if current_user.est_superutilisateur:  # Superutilisateur OK
            return f(*args, **kwargs)

        user_roles_in_asso = [
            role for role in current_user.associations if role.mandat.association_id == association_id
        ]
        if not user_roles_in_asso:
            return jsonify({"message": "Vous n'avez pas les permissions pour effectuer cette action"}), 403

        if not (mandat or actuel or admin):  # Membre quelconque OK si mandat==False et actuel==False et admin==False
            return f(*args, **kwargs)

        mandats_asso = AssociationMandat.query.filter_by(association_id=association_id).all()
        if mandats_asso:
            # --- Calcul des appartenances
            has_actuel = any(m.actuel for m in mandats_asso)
            if not has_actuel:
                max_position = max(m.position for m in mandats_asso)
                is_membre_actuel = any(role.mandat.position == max_position for role in user_roles_in_asso)
            else:
                is_membre_actuel = any(role.mandat.actuel for role in user_roles_in_asso)

            is_admin = is_admin_asso(current_user, association_id)

            is_membre_mandat = False
            if mandat:
                mandat_id = kwargs.get("mandat_id")
                if mandat_id is None:
                    return jsonify({"message": "l'URL doit contenir l'id du mandat."}), 400

                is_membre_mandat = any(role.mandat.id == mandat_id for role in user_roles_in_asso)

            if (
                (admin and is_admin)
                or (actuel and (is_admin or is_membre_actuel))
                or (mandat and (is_membre_mandat or is_admin or is_membre_actuel))
            ):
                return f(*args, **kwargs)

        return jsonify({"message": "Vous n'avez pas les permissions pour effectuer cette action"}), 403

    return decorated_function


def a_permission(*args1):
    """
    Vérifie que l'utilisateur qui fait la requete a au moins une des permissions
    """

    def decorated_function(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            if current_user.is_authenticated and current_user.est_superutilisateur:
                return f(*args, **kwargs)

            if any([has_permission(current_user, perm) for perm in args1]):
                return f(*args, **kwargs)
            abort(403)

        return wrapper

    return decorated_function


def hors_mode_parrainage(f):
    """
    Vérifie que l'on est hors période de parrainge pour autoriser la fonction.
    Si baptise est True, alors seuls les utilisateurs non baptisés sont bloqués
    """

    @wraps(f)
    def decorated_function(*args, **kwargs):
        if get_global_var("mode_parrainage_actif") == "False" or (
            current_user.is_authenticated and (current_user.est_baptise or current_user.est_superutilisateur)
        ):
            return f(*args, **kwargs)
        else:
            return jsonify({"message": "Mode parrainage activé"}), 403

    return decorated_function


def cle_api_autorisee(f):
    """Permet l'utilisation de cette route avec une clé d'API."""
    f._allow_api_key = True
    return f


@contextmanager
def verrou_redis(cle: str, timeout: float = 300):
    """Acquiert un verrou Redis non-bloquant et le relâche proprement en sortie de bloc."""
    lock = redis_client.lock(f"lock:{cle}", timeout=timeout, blocking=False, thread_local=False)
    acquis = lock.acquire()
    try:
        yield acquis
    finally:
        if acquis:
            try:
                lock.release()
            except redis.exceptions.LockError:
                pass
