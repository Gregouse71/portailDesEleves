from flask import Blueprint, request, jsonify
from flask_login import login_required, current_user
from sqlalchemy import func, desc, asc, case
from datetime import date

from app.utils.decorators import a_permission
from app.services.services_sondages import (
    obtenir_sondage_du_jour_et_votes,
    sondage_dhier,
    creer_vote_sondage_du_jour,
    ErreurSondage,
    valider_sondage,
    supprimer_sondage,
    proposer_sondage,
    sondage_suivant,
    obtenir_sondages_non_valide,
    get_rang,
    obtenir_historique_sondages,
)
from app.models.models_utilisateurs import Utilisateur
from app.models.models_sondages import Sondage


# Creer le blueprint pour les sondages
controllers_sondages = Blueprint("controllers_sondages", __name__)


@controllers_sondages.route("/sondage_du_jour", methods=["GET"])
@login_required
def route_sondage_du_jour():
    """
    Recupere les informations sur le sondage du jour : question, reponses et votes.
    """
    resultat = obtenir_sondage_du_jour_et_votes()
    if resultat:
        question_du_jour, reponses, votes_par_question = resultat

        if current_user.vote_sondaj_du_jour is None:
            votes_par_question = [0 for i in range(len(votes_par_question))]  # TODO: pq faire ça ? Cause des bugs

        # Retourner les données sous forme de JSON
        ret = {
            "is_sondage": True,
            "question": question_du_jour,  # quel est le meilleur etage ?
            "reponses": reponses,  # ["piche", "straal", "bench"]
            "votes": votes_par_question,  # [0,1,8]
        }
    else:
        ret = {"is_sondage": False}

    ret["hier"] = sondage_dhier()

    return jsonify(ret), 200


# /!\ ajouter un decorateur pour verifier qu'il y a bien un sondage aujourd'hui
@controllers_sondages.route("/voter_sondage/<int:vote>", methods=["POST"])
@login_required
def route_voter_sondage(vote: int):
    """
    Permet a un utilisateur de voter pour une reponse dans le sondage du jour.
    """
    try:
        creer_vote_sondage_du_jour(current_user, vote)
        return jsonify({"message": "Vote enregistré avec succès"}), 200
    except ErreurSondage as e:
        return jsonify({"message": str(e)}), 500


@controllers_sondages.route("/route_valider_sondage/<int:id_sondage>", methods=["POST"])
@login_required
@a_permission("vp_sondaj")
def route_valider_sondage(id_sondage: int):
    """
    Permet a un vp sondaj de valider un sondage propose.
    """
    try:
        valider_sondage(id_sondage)
        return jsonify({"message": "Sondage validé avec succès"}), 200
    except ErreurSondage as e:
        return jsonify({"message": str(e)}), 500


@controllers_sondages.route("/route_supprimer_sondage/<int:id_sondage>", methods=["POST"])
@login_required
def route_supprimer_sondage(id_sondage: int):
    """
    Permet a un vp sondaj de supprimer un sondage propose.
    """
    try:
        supprimer_sondage(id_sondage)
        return jsonify({"message": "Sondage supprimé avec succès"}), 200
    except ErreurSondage as e:
        return jsonify({"message": str(e)}), 500


@controllers_sondages.route("/proposer_sondage", methods=["POST"])
@login_required
def route_proposer_sondage():
    """
    Permet de proposer un sondage depuis le form React
    """
    data = request.get_json()  # Récupère les données JSON envoyées par React
    question = data.get("question")
    reponses = data.get("reponses")
    # Si question ou réponses manquantes, retour d'erreur
    if not question or not reponses or len(reponses) < 2 or len(reponses) > 4:
        return jsonify({"message": "Erreur : La question doit avoir entre 2 et 4 réponses."}), 400

    # Appel de la fonction proposer_sondage pour enregistrer le sondage dans la base de données
    try:
        proposer_sondage(question, list(reponses), current_user)  # Appel de la fonction de service
        return jsonify({"etat": True, "message": "Sondage créé avec succès!"}), 201
    except Exception as e:
        return jsonify({"etat": False, "message": f"Erreur lors de la création du sondage: {str(e)}"}), 500


# sera execute automatiquement chaque jour a minuit
@controllers_sondages.route("/sondage_suivant", methods=["POST"])
@login_required
@a_permission("vp_sondaj")
def route_sondage_suivant():
    try:
        sondage_suivant()
        return jsonify({"message": "success"}), 200
    except Exception as e:
        return jsonify({"message": f"Erreur lors du passage au sondage suivant : {str(e)}"}), 500


@controllers_sondages.route("/obtenir_sondages_en_attente", methods=["GET"])
@login_required
@a_permission("vp_sondaj")
def route_obtenir_sondages_en_attente():
    try:
        sondages = obtenir_sondages_non_valide()
        a_venir = Sondage.query.filter_by(autorise=True, archive=False).count()
        return jsonify({"sondages": sondages, "a_venir": a_venir}), 200

    except Exception as e:
        return jsonify({"message": f"Erreur lors du chargement des sondages : {str(e)}"}), 500


@controllers_sondages.get("/scores")
@login_required
def get_scores_sondages():
    max_votes = Utilisateur.query.order_by(desc(Utilisateur.nombre_votes)).limit(10).all()

    top_recent = Utilisateur.query.order_by(desc(Utilisateur.score_recent)).limit(10).all()
    top_recent_neg = Utilisateur.query.order_by(asc(Utilisateur.score_recent)).limit(10).all()
    top_global_con = Utilisateur.query.order_by(desc(Utilisateur.score_global_con)).limit(10).all()
    top_global_div = Utilisateur.query.order_by(desc(Utilisateur.score_global_div)).limit(10).all()

    # --- Contexte utilisateur pour le classement des votes ---
    contexte_votes = None

    if current_user.id not in [u.id for u in max_votes]:
        mon_votes = current_user.nombre_votes
        distance_promo = func.abs(Utilisateur.promotion - current_user.promotion)
        # 0 si même cycle que l'utilisateur courant, 1 sinon -> trié en premier
        meme_cycle = case((Utilisateur.cycle == current_user.cycle, 0), else_=1)

        # Palier juste au-dessus : votes strictement supérieurs,
        # priorité : palier le plus proche > promotion la plus proche > même cycle
        avant = (
            Utilisateur.query.filter(Utilisateur.nombre_votes > mon_votes)
            .order_by(asc(Utilisateur.nombre_votes), asc(distance_promo), asc(meme_cycle))
            .first()
        )

        # Juste en dessous : votes <= aux miens (peut être ex æquo)
        apres = (
            Utilisateur.query.filter(Utilisateur.nombre_votes <= mon_votes, Utilisateur.id != current_user.id)
            .order_by(desc(Utilisateur.nombre_votes), asc(distance_promo), asc(meme_cycle))
            .first()
        )

        contexte_votes = {
            "avant": {"rang": get_rang(avant.nombre_votes), "utilisateur": avant.to_dict()} if avant else None,
            "moi": {"rang": get_rang(mon_votes), "utilisateur": current_user.to_dict()},
            "apres": {"rang": get_rang(apres.nombre_votes), "utilisateur": apres.to_dict()} if apres else None,
        }

    return jsonify(
        {
            "mon_score_recent": current_user.score_recent,
            "mon_score_global": [current_user.score_global_con, current_user.score_global_div],
            "max_votes": [u.to_dict() for u in max_votes],
            "contexte_votes": contexte_votes,
            "recent": [[u.to_dict() for u in top_recent], [u.to_dict() for u in top_recent_neg]],
            "global": [
                [u.to_dict(victoires=True) for u in top_global_con],
                [u.to_dict(defaites=True) for u in top_global_div],
            ],
        }
    ), 200


@controllers_sondages.route("/historique", methods=["GET"])
@login_required
def route_historique_sondages():
    """
    Historique paginé des anciens sondages, avec filtres (dates, mot-clé).
    Paramètres : page, par_page, date_debut, date_fin (YYYY-MM-DD), q
    """
    try:
        page = max(request.args.get("page", 1, type=int), 1)
        par_page = min(max(request.args.get("par_page", 10, type=int), 1), 120)
        date_debut = date.fromisoformat(request.args["date_debut"]) if request.args.get("date_debut") else None
        date_fin = date.fromisoformat(request.args["date_fin"]) if request.args.get("date_fin") else None
    except ValueError:
        return jsonify({"message": "Paramètres invalides (dates au format YYYY-MM-DD)."}), 400

    mot_cle = request.args.get("q", "").strip() or None

    # Les sondages publiés avant le 28 août sont invisibles pour les non-baptisés
    if not current_user.est_baptise:
        rentree = date(date.today().year, 8, 28)
        if date_debut is None or date_debut < rentree:
            date_debut = rentree
    try:
        return jsonify(obtenir_historique_sondages(current_user.id, page, par_page, date_debut, date_fin, mot_cle)), 200
    except Exception as e:
        return jsonify({"message": f"Erreur lors du chargement de l'historique : {str(e)}"}), 500
