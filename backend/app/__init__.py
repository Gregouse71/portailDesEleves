from config import Config

if Config.START_SCHEDULER:
    from gevent import monkey

    monkey.patch_all()

"""
Ce fichier crée et initialise l'application et les extensions. Il charge la configuration
et enregistre les blueprints.

Il est execute pour initialiser l'application.
"""

from flask import Flask, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix
from authlib.integrations.sqla_oauth2 import create_query_client_func, create_save_token_func

from .extensions import (
    db,
    migrate,
    limiter,
    login_manager,
    socketio,
    scheduler,
    cors,
    swagger,
    require_oauth,
    authorization,
)
from app.services.services_cles_api import utiliser_cle

import os

# Authlib refuse l'OAuth sur une requête qu'il voit en HTTP.
# Cette variable permet de tester en local sans HTTPS.
if Config.AUTHLIB_INSECURE_TRANSPORT:
    os.environ["AUTHLIB_INSECURE_TRANSPORT"] = "1"
else:
    os.environ.pop("AUTHLIB_INSECURE_TRANSPORT", None)


def create_app(config: Config):
    # Creation de l'instance de l'application Flask
    app = Flask(__name__)
    # Chargement de la configuration
    app.config.from_object(config)

    # Initialisation des extensions avec l'application
    if not app.config.get("TESTING"):
        limiter.init_app(app)
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    socketio.init_app(app)
    scheduler.init_app(app)
    cors.init_app(app)
    # session.init_app(app)
    # Trust more proxy headers for better URL detection (proto, host, etc.)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=2, x_proto=1, x_host=1, x_port=1, x_prefix=1)

    from .models import Utilisateur  # Importer la classe Utilisateur

    # Definir la fonction user_loader, pour connexion classique
    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(Utilisateur, int(user_id))  # Charger l'utilisateur par ID

    @login_manager.request_loader
    def load_user_from_request(req):
        view_func = app.view_functions.get(req.endpoint)
        if not view_func or not getattr(view_func, "_allow_api_key", False):
            return None
        cle = req.headers.get("X-API-KEY")
        return utiliser_cle(cle)

    # Importer et enregistrer le blueprint global API
    from app.controllers import api

    app.register_blueprint(api, url_prefix="/api")
    # Initialisation du swagger
    swagger.init_app(app)

    # permet d'avoir accès au fichier upload
    # ne pas supprimer
    UPLOAD_FOLDER = os.path.join(os.getcwd(), Config.UPLOAD_BASE_FOLDER)

    @app.route("/upload/<path:filename>")
    def serve_file(filename):
        return send_from_directory(UPLOAD_FOLDER, filename)

    from app.models import OAuth2Client, OAuth2Token, AuthorizationCodeGrant, OpenIDCode
    from authlib.oauth2.rfc7636 import CodeChallenge
    from authlib.oauth2.rfc6750 import BearerTokenValidator

    class MyBearerTokenValidator(BearerTokenValidator):
        def authenticate_token(self, token_string):
            return OAuth2Token.query.filter_by(access_token=token_string).first()

    class OptionalCodeChallenge(CodeChallenge):
        def is_code_challenge_required(self, request):
            return False

    require_oauth.register_token_validator(MyBearerTokenValidator())

    # OAth2 setup
    def resolve_jwks():
        from joserfc import jwk

        with open("oauthkey.pem", "rb") as f:
            key = jwk.import_key(f.read(), "RSA", {"kid": "main-key", "use": "sig", "alg": "RS256"})
        return jwk.KeySet([key])

    query_client = create_query_client_func(db.session, OAuth2Client)
    save_token = create_save_token_func(db.session, OAuth2Token)
    authorization.init_app(app, query_client=query_client, save_token=save_token, resolve_jwks=resolve_jwks)
    authorization.register_grant(AuthorizationCodeGrant, [OpenIDCode(require_nonce=False), OptionalCodeChallenge()])

    from .tasks import demarrer_scheduler

    if Config.START_SCHEDULER and not app.config.get("TESTING"):
        demarrer_scheduler()
    return socketio, app
