from flask import Blueprint, jsonify, request

from app import db
from app.services.services_global import get_global_var, set_global_var
from app.utils.decorators import superutilisateur_required

# Creer le blueprint pour les utilisateurs
controllers_global = Blueprint("controllers_global", __name__)


@controllers_global.get("/mode_parrainage")
@superutilisateur_required
def obtenir_mode_parrainage():
    return jsonify(get_global_var("mode_parrainage_actif") == "True"), 200


@controllers_global.put("/mode_parrainage")
@superutilisateur_required
def changer_mode_parrainage():
    actif = request.json.get("actif") is True
    set_global_var("mode_parrainage_actif", str(actif))
    db.session.commit()
    return jsonify({"actif": actif}), 200
