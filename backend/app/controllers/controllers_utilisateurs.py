from flask import Blueprint, request, jsonify
from flask_login import login_required, current_user
from sqlalchemy import desc, asc, case
from datetime import date

from app import db
from app.extensions import limiter
from app.utils.verification_format import valider_questions_du_portail
from app.utils.decorators import superutilisateur_required, a_permission, hors_mode_parrainage, cle_api_autorisee
from app.services.services_utilisateurs import (
    supprimer_co,
    ajouter_co,
    changer_co,
    prochains_anniv,
    annuaire,
    supprimer_fillots,
    changer_marrain,
    add_utilisateur,
    set_user_photo,
    set_user_banniere,
    get_user_media,
    get_utilisateur,
    obtenir_famille,
    obtenir_chemin,
)
from app.services.services_import import (
    associer_photos,
    creer_utilisateurs,
    generer_nom_utilisateur,
    lire_csv,
    simplifier,
    utilisateurs_par_nom,
)
from app.services.services_media import upload_media, delete_media
from app.models.models_utilisateurs import Utilisateur
from app.models.models_associations import AssociationMembre, AssociationMandat
from app.models.models_media import ElementMedia


# Creer le blueprint pour les utilisateurs
controllers_utilisateurs = Blueprint("controllers_utilisateurs", __name__)


@controllers_utilisateurs.route("/obtenir_liste_utilisateurs/<string:promo>/<string:cycles>", methods=["GET"])
@login_required
def obtenir_liste_utilisateurs(promo: str, cycles: str):
    """
    Renvoie la liste des utilisateurs par cycle et par promotion
    - cycles est une liste en string de la forme "ic,ast"
    - Ne fonctionne pas pour renvoyer la de
    """
    str_cycles = cycles.split(",")
    valid_cycles = {"ic", "ast", "vs", "ev", "isup"}
    # Vérification des cycles
    for cycle in str_cycles:
        if cycle not in valid_cycles:
            return jsonify({"message": f"Erreur : cycle invalide '{cycle}'. Valeurs autorisées: {valid_cycles}"}), 400
    # Récupération des utilisateurs avec seulement les champs nécessaires
    utilisateurs = (
        Utilisateur.query.filter(
            Utilisateur.promotion == promo, Utilisateur.cycle.in_(str_cycles), Utilisateur.est_visible
        )
        .order_by(Utilisateur.nom)
        .all()
    )
    # Conversion en JSON
    cycle = {"ic": 1, "isup": 2, "ast": 3, "vs": 4}
    liste_utilisateurs = [u.to_small_dict() for u in utilisateurs]
    return jsonify(sorted(liste_utilisateurs, key=lambda x: cycle[x["cycle"]] if x["cycle"] in cycle else 10)), 200


@controllers_utilisateurs.route("/obtenir_liste_des_promos", methods=["GET"])
@login_required
def obtenir_liste_des_promos():
    """Renvoie la liste des promotions au format JSON"""
    promotions = db.session.query(Utilisateur.promotion).distinct().all()
    promotions_list = [
        promo[0] for promo in promotions if promo[0] is not None and promo[0] != "00"
    ]  # Exclure les None
    return jsonify(promotions_list)


@controllers_utilisateurs.route("/charger_utilisateurs", defaults={"promo": None})
@controllers_utilisateurs.route("/charger_utilisateurs/<int:promo>", methods=["GET"])
@login_required
def charger_utilisateurs(promo: int):
    """
    Charge la liste des utilisateurs d'une promo donnée ou de tous les utilisateurs si aucune promo n'est spécifiée.
    """
    if promo:
        utilisateurs = Utilisateur.query.filter_by(promotion=promo).all()
    else:
        utilisateurs = Utilisateur.query.all()

    return jsonify([u.to_small_dict() for u in utilisateurs]), 200


# routes API :
# /!\ NON securisé. Doit être utilisé pour de l'affichage uniquement,
# chaque route sensible doit avoir le decorateur @superutilisateur_required
@controllers_utilisateurs.route("/verifier_superutilisateur", methods=["GET"])
@login_required
def verifier_superutilisateur():
    """
    Vérifie si l'utilisateur connecté est un superutilisateur.
    Retourne { "is_superuser": True } si oui, sinon { "is_superuser": False }.
    """
    return jsonify({"is_superuser": current_user.est_superutilisateur})


@controllers_utilisateurs.route("/obtenir_id_par_nomutilisateur/<string:nom_utilisateur>", methods=["GET"])
@login_required
def obtenir_id_par_nomutilisateur(nom_utilisateur: str):
    """
    Récupère l'ID d'un utilisateur à partir de son nom d'utilisateur.
    """
    utilisateur = Utilisateur.query.filter_by(nom_utilisateur=nom_utilisateur).first()
    if utilisateur:
        return jsonify({"success": True, "id_utilisateur": utilisateur.id}), 200
    else:
        return jsonify({"success": False, "message": "Utilisateur introuvable"}), 404


@controllers_utilisateurs.route("/obtenir_infos_profil/<int:user_id>", methods=["GET"])
@login_required
def obtenir_infos_profil(user_id: int):
    """
    Fournit les informations affichees sur le profil d'un utilisateur
    """
    utilisateur = db.session.get(Utilisateur, user_id)
    if not utilisateur:
        return jsonify({"message": "Utilisateur non trouvé"}), 404
    else:
        return jsonify(utilisateur.to_dict()), 200


@controllers_utilisateurs.route("/assos_utilisateur/<int:user_id>", methods=["GET", "POST"])
@login_required
def assos_utilisateur(user_id: int):
    """
    Renvoie les assos de l'utilisateur, avec leurs noms et le rôle dans l'asso
    """
    utilisateur = db.session.get(Utilisateur, user_id)
    if not utilisateur:
        return jsonify({"message": "Utilisateur non trouvé"}), 404

    roles = (
        AssociationMembre.query.filter_by(utilisateur_id=user_id)
        .join(AssociationMembre.mandat)
        .join(AssociationMandat.association)
        .order_by(case((AssociationMembre.ordre == None, 1), else_=0), asc(AssociationMembre.ordre))
        .all()
    )

    current_user_is_baptise = current_user.est_baptise or current_user.est_superutilisateur

    actuel_assos = []
    ancien_assos = []

    for role in roles:
        # Check if the association should be hidden from non-baptized users
        if role.mandat.association.a_cacher_aux_nouveaux and not current_user_is_baptise:
            continue  # Skip this association

        mandat_logo = role.mandat.get_logo_file()
        img = mandat_logo if mandat_logo else role.mandat.association.get_photo_file()

        asso_data = {
            "role": role.role,
            "mandat": role.mandat.nom,
            "asso_id": role.mandat.association_id,
            "mandat_id": role.mandat_id,
            "img": img,
        }
        if role.mandat.actuel:
            actuel_assos.append(asso_data)
        else:
            ancien_assos.append(asso_data)

    data = {"actuel": actuel_assos, "ancien": ancien_assos}
    return jsonify(data)


@controllers_utilisateurs.route("/questions_reponses/<int:user_id>", methods=["GET", "POST"])
@login_required
def questions_reponses(user_id: int):
    """
    Renvoie ou modifie les réponses au questions du portail
    """
    utilisateur = db.session.get(Utilisateur, user_id)
    if not utilisateur:
        return jsonify({"message": "Utilisateur non trouvé"}), 404

    if request.method == "GET":
        return jsonify(utilisateur.questions_reponses_du_portail), 200

    elif request.method == "POST":
        if not (user_id == current_user.id or current_user.est_superutilisateur):
            return jsonify({"message": "Pas le droit"}), 401

        data = request.get_json()
        if not valider_questions_du_portail(data):
            return jsonify({"message": "Reponses mal formées"}), 400
        utilisateur.questions_reponses_du_portail = data
        db.session.add(utilisateur)
        db.session.commit()
        return jsonify({"message": "Reponses patchées"}), 200


@controllers_utilisateurs.route("/infos/<int:user_id>", methods=["POST"])
@login_required
def set_user_infos(user_id: int):
    """
    Modifie les infos de la page d'un utilisateur
    """
    utilisateur = db.session.get(Utilisateur, user_id)
    if not utilisateur:
        return jsonify({"message": "Utilisateur non trouvé"}), 404

    if not (user_id == current_user.id or current_user.est_superutilisateur):
        return jsonify({"message": "Pas le droit"}), 401

    data = request.get_json()

    try:
        utilisateur.update(data)
        if current_user.est_superutilisateur:
            utilisateur.update_par_superutilisateur(data)
    except ValueError as e:
        db.session.rollback()
        return jsonify({"message": str(e)}), 400
    db.session.add(utilisateur)
    db.session.commit()
    return jsonify(utilisateur.to_dict()), 200


@controllers_utilisateurs.post("/content/<int:user_id>")
@login_required
def add_content_to_user(user_id: int):
    """
    Ajoute un contenu (photo ou lien vidéo/iframe) pour un utilisateur.
    """
    if not (user_id == current_user.id or current_user.est_superutilisateur):
        return jsonify({"message": "Action non autorisée"}), 403

    if request.is_json:
        data = request.get_json() or {}
        input_url = data.get("url")
        if not input_url:
            return jsonify({"message": "Aucune URL fournie"}), 400

        media = upload_media("utilisateurs", url=input_url, user_id=user_id)
        if media is None:
            return jsonify({"message": "Lien URL invalide"}), 400
        return jsonify(
            {"message": "Lien vidéo ajouté avec succès", "file_name": media.file_path, "media_id": media.id}
        ), 200

    else:
        if "file" not in request.files:
            return jsonify({"message": "Aucun fichier n'a été envoyé"}), 400

        file = request.files["file"]
        media = upload_media("utilisateurs", file=file, user_id=user_id)
        if not media:
            return jsonify({"message": "Impossible de créer le fichier."}), 400

    return jsonify(
        {"message": "Fichier téléversé avec succès", "file_name": media.file_path, "media_id": media.id}
    ), 200


@controllers_utilisateurs.get("/content/<int:user_id>")
@login_required
def get_content_user(user_id: int):
    files = get_user_media(user_id)
    return jsonify(files), 200


@controllers_utilisateurs.delete("/content/<int:media_id>")
@login_required
def delete_content_user(media_id):
    """
    Supprime un contenu (photo) pour un utilisateur.
    """
    media = db.session.get(ElementMedia, media_id)
    if media is None:
        return jsonify({"message": "Media non trouvé"}), 404

    if not (media.utilisateur_id == current_user.id or current_user.est_superutilisateur):
        return jsonify({"message": "Action non autorisée"}), 403

    cached_media_id = media.id

    if not delete_media(media):
        return jsonify({"message": "Media protégé"}), 400
    for u in Utilisateur.query.filter_by(banniere_id=cached_media_id).all():
        u.banniere_id = None
    for u in Utilisateur.query.filter_by(photo_id=cached_media_id).all():
        u.photo_id = None
    db.session.commit()

    return jsonify({"message": "Media supprimé avec succès"}), 200


@controllers_utilisateurs.put("/content/<int:media_id>")
@login_required
def rename_content_user(media_id):
    """
    Renomme un contenu (photo ou vidéo) pour un utilisateur.
    """
    media = db.session.get(ElementMedia, media_id)
    if media is None:
        return jsonify({"message": "Media non trouvé"}), 404

    if not (media.utilisateur_id == current_user.id or current_user.est_superutilisateur):
        return jsonify({"message": "Action non autorisée"}), 403

    data = request.get_json() or {}
    new_name = data.get("name")
    if not new_name:
        return jsonify({"message": "Nom manquant"}), 400

    try:
        media.nom = new_name
        db.session.commit()
        return jsonify({"message": "Media renommé avec succès", "nom": media.nom}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"message": f"Erreur lors du renommage : {str(e)}"}), 500


@controllers_utilisateurs.route("/<int:user_id>/modifier_photo/<int:new_id>", methods=["POST"])
@login_required
def modifier_photo_utilisateur(user_id: int, new_id: int):
    """
    Modifie la photo de profil d'un utilisateur.
    """
    utilisateur = db.session.get(Utilisateur, user_id)
    if not utilisateur:
        return jsonify({"message": "Utilisateur non trouvé"}), 404

    if not (user_id == current_user.id or current_user.est_superutilisateur):
        return jsonify({"message": "Action non autorisée"}), 403

    set_user_photo(user_id, new_id)

    return jsonify({"message": "Photo de profil mise à jour avec succès"}), 200


@controllers_utilisateurs.post("/<int:user_id>/modifier_banniere")
@login_required
def modifier_banniere_utilisateur(user_id: int):
    """
    Modifie la bannière d'un utilisateur.
    """
    if not (user_id == current_user.id or current_user.est_superutilisateur):
        return jsonify({"message": "Action non autorisée"}), 403

    data = request.get_json()
    new_name = data.get("banniere")

    set_user_banniere(user_id, new_name)

    return jsonify({"message": "Bannière mise à jour avec succès"}), 200


@controllers_utilisateurs.route("/supprimer_co/<int:co_id>", methods=["DELETE"])
@login_required
def route_supprimer_co(co_id: int):
    """
    Supprime un co de l'utilisateur connecte et de son co
    """
    utilisateur = current_user
    co = db.session.get(Utilisateur, co_id)
    if not co:
        return jsonify({"message": "Co non trouvé"}), 404
    try:
        supprimer_co(utilisateur, co)
        return jsonify({"message": "Lien de co supprime avec succes"}), 200
    except Exception as e:
        return jsonify({"message": f"Erreur lors de la suppression du lien de co : {str(e)}"}), 500


@controllers_utilisateurs.route("/ajouter_co/<int:new_co_id>", methods=["POST"])
@login_required
def route_ajouter_co(new_co_id: int):
    """
    Cree un lien de colocation entre deux utilisateurs en modifiant leurs attributs.
    """
    co = db.session.get(Utilisateur, new_co_id)
    if not co:
        return jsonify({"message": "Utilisateur Co non trouve"}), 404
    try:
        ajouter_co(current_user, co)
        return jsonify({"message": "Lien de co cree avec succes"}), 200
    except Exception as e:
        return jsonify({"message": f"Erreur lors de la creation du lien de co : {str(e)}"}), 500


@controllers_utilisateurs.route("/changer_co", methods=["POST"])
@login_required
def route_changer_co():
    """
    Change le co d'un utilisateur.
    Prend un JSON avec "user_id" and "co_ids".
    """
    data = request.get_json()
    user_id = int(data.get("user_id"))
    co_ids = data.get("co_ids")

    user = db.session.get(Utilisateur, user_id)
    if not user:
        return jsonify({"message": "Utilisateur non trouvé"}), 404

    if not (user_id == current_user.id or current_user.est_superutilisateur):
        return jsonify({"message": "Action non autorisée"}), 403

    if co_ids:
        cos = [db.session.get(Utilisateur, co_id) for co_id in co_ids]
        if None in cos:
            return jsonify({"message": "Un ou plusieurs cos n'ont pas été trouvés"}), 404
        changer_co(user, cos)
    else:
        changer_co(user, [])

    return jsonify({"message": "Co mis à jour avec succès"}), 200


# Ajouter un decorateur qui verifie si on a le droit de modifier sa genealogie (variable globale mise a True pendant le parrainnage)


@controllers_utilisateurs.route("/select_fillots", methods=["POST"])
@login_required
@hors_mode_parrainage
@a_permission("vpp")
def route_selectionner_fillots():
    """
    Définit la liste de fillots pour un utilisateur donné.
    Prend un JSON avec "user_id" et "fillots_ids".
    """
    data = request.get_json()
    user_id = int(data.get("user_id"))
    fillots_id_list = data.get("fillots_ids")

    if not user_id or fillots_id_list is None:
        return jsonify({"message": "user_id et fillots_ids requis"}), 400

    marrain = db.session.get(Utilisateur, user_id)
    if not marrain:
        return jsonify({"message": "Utilisateur (marrain) non trouvé"}), 404

    if not isinstance(fillots_id_list, list) or not all(isinstance(i, int) for i in fillots_id_list):
        return jsonify({"message": "La liste d'IDs de fillots est invalide"}), 400

    fillots_list = [db.session.get(Utilisateur, id_fillot) for id_fillot in fillots_id_list]

    if None in fillots_list:
        return jsonify({"message": "Un ou plusieurs IDs de fillots sont invalides"}), 404

    try:
        marrain.fillots = fillots_list
        db.session.commit()
        return jsonify({"message": "Fillots mis à jour avec succès"}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"message": f"Erreur lors de la mise à jour des fillots : {str(e)}"}), 500


@controllers_utilisateurs.route("/select_marrains", methods=["POST"])
@login_required
@hors_mode_parrainage
@a_permission("vpp")
def route_selectionner_marrains():
    """
    Définit la liste de marrains pour un utilisateur donné.
    Prend un JSON avec "user_id" et "marrains_id".
    """
    data = request.get_json()
    user_id = int(data.get("user_id"))
    marrains_id_list = data.get("marrains_id")

    if not user_id or marrains_id_list is None:
        return jsonify({"message": "user_id et marrains_id requis"}), 400

    fillot = db.session.get(Utilisateur, user_id)
    if not fillot:
        return jsonify({"message": "Utilisateur (fillot) non trouvé"}), 404

    if not isinstance(marrains_id_list, list) or not all(isinstance(i, int) for i in marrains_id_list):
        return jsonify({"message": "La liste d'IDs de marrains est invalide"}), 400

    marrains_list = [db.session.get(Utilisateur, id_marrain) for id_marrain in marrains_id_list]

    if None in marrains_list:
        return jsonify({"message": "Un ou plusieurs IDs de fillots sont invalides"}), 404

    try:
        fillot.marrains = marrains_list
        db.session.commit()
        return jsonify({"message": "Marrains mis à jour avec succès"}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"message": f"Erreur lors de la mise à jour des marrains : {str(e)}"}), 500


@controllers_utilisateurs.route("/prochains_anniv", methods=["GET"])
@cle_api_autorisee
@login_required
def route_get_anniv():
    """
    Renvoie la liste des prochains anniversaires
    ---
    summary: "Récupère les anniversaires à venir"
    description: >
      Renvoie la liste des anniversaires à venir groupés par date,
      filtrés sur les 4 dernières promotions.
    tags:
      - "Utilisateurs"
    parameters:
      - name: "debut"
        in: "query"
        required: false
        description: "Date de départ (format ISO). Par défaut : date du jour."
        schema:
          type: "string"
          format: "date"
      - name: "fin"
        in: "query"
        required: false
        description: "Date de fin (format ISO). Par défaut : 7 jours après la date de début."
        schema:
          type: "string"
          format: "date"
    responses:
      200:
        description: "Liste chronologique des anniversaires groupés par date."
      400:
        description: "Paramètre de date invalide."
    """
    data = request.args
    try:
        debut = date.fromisoformat(data.get("debut")) if data.get("debut") is not None else None
        fin = date.fromisoformat(data.get("fin")) if data.get("fin") is not None else None
    except ValueError:
        return jsonify({"message": "Format de date invalide : YYYY-MM-DD requis"}), 400
    return jsonify(prochains_anniv(debut=debut, fin=fin)), 200


@controllers_utilisateurs.route("/annuaire", methods=["GET"])
@cle_api_autorisee
@login_required
@limiter.limit("60/minute")
def route_annuaire():
    """
    Renvoie l'annuaire des élèves, page par page
    ---
    summary: "Récupère l'annuaire des élèves"
    description: >
      Renvoie les utilisateurs ayant une promotion, triés par identifiant,
      avec leurs seuls champs d'annuaire : id, nom d'utilisateur, prénom, nom,
      email, promotion, cycle et photo.
    tags:
      - "Utilisateurs"
    parameters:
      - name: "page"
        in: "query"
        required: false
        description: "Numéro de la page. Par défaut : 1."
        schema:
          type: "integer"
      - name: "per_page"
        in: "query"
        required: false
        description: "Nombre d'élèves par page, 1000 au plus. Par défaut : 500."
        schema:
          type: "integer"
      - name: "promo"
        in: "query"
        required: false
        description: "Ne renvoie que cette promotion."
        schema:
          type: "string"
      - name: "cycle"
        in: "query"
        required: false
        description: "Ne renvoie que ce cycle (ic, ast, vs, ev, isup)."
        schema:
          type: "string"
      - name: "depuis_id"
        in: "query"
        required: false
        description: "Ne renvoie que les utilisateurs d'identifiant supérieur."
        schema:
          type: "integer"
    responses:
      200:
        description: "Une page de l'annuaire : items, total, page, pages, per_page."
    """
    data = request.args
    page = max(1, data.get("page", 1, type=int))
    par_page = min(1000, max(1, data.get("per_page", 500, type=int)))
    ret = annuaire(
        page, par_page, promo=data.get("promo"), cycle=data.get("cycle"), depuis_id=data.get("depuis_id", type=int)
    )
    return jsonify(ret), 200


@controllers_utilisateurs.route("/add_utilisateur", methods=["POST"])
@superutilisateur_required
def route_add_utilisateur():
    data = request.form
    photo = request.files.get("photo")
    try:
        nom_utilisateur = data["nom_utilisateur"]
        email = data["email"]
        nom = data["nom"]
        prenom = data["prenom"]
        promotion = data["promotion"]
        cycle = data["cycle"].lower()
    except KeyError as e:
        return jsonify({"message": f"Au moins un champ est manquant pour l'ajout d'un utilisateur: {str(e)}"}), 400
    try:
        user_id = add_utilisateur(
            nom_utilisateur=nom_utilisateur, email=email, prenom=prenom, nom=nom, promotion=promotion, cycle=cycle
        )
        if photo:
            media = upload_media("utilisateurs", file=photo, user_id=user_id, protege=True)
            if media and not isinstance(media, tuple):
                set_user_photo(user_id, media.id)
        return jsonify({"message": "Utilisateur ajouté avec succès"}), 201
    except ValueError as e:
        return jsonify({"message": f"Au moins un champ est invalide pour l'ajout d'un utilisateur: {str(e)}"}), 400
    except Exception as e:
        db.session.rollback()
        return jsonify({"message": f"Erreur lors de l'ajout d'un utilisateur : {str(e)}"}), 500


@controllers_utilisateurs.post("/search")
@login_required
def search_users():
    """
    Search for users by username, first name, last name or phone number.
    """
    data = request.json
    query = data.get("query")
    limit = data.get("limit")
    offset = data.get("offset")
    try:
        search_term = f"%{query}%"
        query = Utilisateur.query.order_by(desc(Utilisateur.promotion)).filter(
            Utilisateur.est_visible,
            (Utilisateur.nom_utilisateur.ilike(search_term))
            | (Utilisateur.prenom.ilike(search_term))
            | (Utilisateur.nom.ilike(search_term))
            | (Utilisateur.telephone.ilike(search_term)),
        )
        if limit:
            query = query.limit(limit)
        if offset:
            query = query.offset(offset)
        users = query.all()

        user_list = [user.to_dict() for user in users]

        return jsonify(user_list)
    except Exception as e:
        return jsonify({"message": f"Erreur lors de la recherche : {str(e)}"}), 500


@controllers_utilisateurs.post("/process_list")
@login_required
@superutilisateur_required
def process_list_utilisateurs():
    file = request.files.get("file")

    if not file:
        return jsonify({"message": "Aucun fichier reçu."}), 400

    try:
        lignes = lire_csv(file.read(), ["promo", "nom", "prenom", "email", "cycle"])
    except ValueError as e:
        return jsonify({"message": str(e)}), 400

    pris = utilisateurs_par_nom()
    utilisateurs = []
    for ligne in lignes:
        nom_utilisateur = (
            ligne.get("nom_utilisateur")
            or ligne.get("nom d'utilisateur")
            or generer_nom_utilisateur(ligne["nom"], ligne["promo"], ligne["cycle"])
        )
        utilisateurs.append(
            {
                "nom_utilisateur": nom_utilisateur,
                "pris_par": pris.get(simplifier(nom_utilisateur)),
                "prenom": ligne["prenom"],
                "nom": ligne["nom"],
                "promotion": ligne["promo"],
                "email": simplifier(ligne["email"]),
                "cycle": ligne["cycle"].lower(),
            }
        )
    return jsonify(utilisateurs), 200


@controllers_utilisateurs.post("/create_bulk")
@login_required
@superutilisateur_required
def add_many_users():
    lst = request.json.get("list")
    if not lst:
        return jsonify({"message": "La liste est vide."}), 400
    return jsonify(creer_utilisateurs(lst)), 200


@controllers_utilisateurs.post("/associer_photos")
@login_required
@superutilisateur_required
def route_associer_photos():
    return jsonify(associer_photos(request.json.get("noms") or [])), 200


@controllers_utilisateurs.post("/<int:user_id>/photo_profil")
@login_required
@superutilisateur_required
def ajouter_photo_profil(user_id: int):
    """
    Enregistre la photo de profil officielle d'un utilisateur, qu'il ne pourra pas supprimer.
    """
    if get_utilisateur(user_id) is None:
        return jsonify({"message": "Utilisateur introuvable."}), 404

    media = upload_media("utilisateurs", file=request.files.get("photo"), user_id=user_id, protege=True)
    if media is None:
        return jsonify({"message": "Format non accepté : il faut une image PNG, JPG ou GIF."}), 400
    set_user_photo(user_id, media.id)
    return jsonify({"photo": media.file_path}), 200


@controllers_utilisateurs.route("/<int:user_id>/ordre_assos", methods=["POST"])
@login_required
def modifier_ordre_assos(user_id: int):
    if not (user_id == current_user.id or current_user.est_superutilisateur):
        return jsonify({"message": "Action non autorisée"}), 403
    data = request.get_json()
    try:
        for item in data:
            membre = AssociationMembre.query.filter_by(utilisateur_id=user_id, mandat_id=item["id"]).first()
            if membre:
                membre.ordre = item["ordre"]
        db.session.commit()
        return jsonify({"message": "Ordre mis à jour avec succès"}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"message": f"Erreur : {str(e)}"}), 500


@controllers_utilisateurs.route("/famille/<int:id_utilisateur>", methods=["GET"])
@login_required
@hors_mode_parrainage
def famille_utilisateur(id_utilisateur):
    utilisateur = get_utilisateur(id_utilisateur)
    if utilisateur is None:
        return jsonify({"message": "Utilisateur introuvable"}), 404
    return jsonify(obtenir_famille(utilisateur))


@controllers_utilisateurs.route("/chemin", methods=["GET"])
@login_required
@hors_mode_parrainage
def chemin_utilisateurs():
    id_depart = request.args.get("depart", type=int)
    id_arrivee = request.args.get("arrivee", type=int)

    if id_depart is None or id_arrivee is None:
        return jsonify({"message": "Paramètres 'depart' et 'arrivee' requis"}), 400

    utilisateur1 = get_utilisateur(id_depart)
    utilisateur2 = get_utilisateur(id_arrivee)
    if utilisateur1 is None or utilisateur2 is None:
        return jsonify({"message": "Utilisateur introuvable"}), 404

    return jsonify(obtenir_chemin(utilisateur1, utilisateur2))
