import base64
from urllib.parse import parse_qs, urlparse

from joserfc import jwk, jwt

from app.models.models_oauth import OAuth2Client


def _creer_client_oauth(db, client_id, redirect_uri, require_baptise=None):
    client = OAuth2Client(
        client_id=client_id,
        client_secret="secret",
        client_id_issued_at=0,
        client_secret_expires_at=0,
    )
    meta = {
        "client_name": client_id,
        "client_uri": "https://exemple.rezal-mdm.com/",
        "grant_types": ["authorization_code"],
        "redirect_uris": [redirect_uri],
        "response_types": ["code"],
        "scope": "openid profile email",
        "token_endpoint_auth_method": "client_secret_basic",
    }
    if require_baptise is not None:
        meta["require_baptise"] = require_baptise
    client.set_client_metadata(meta)
    db.session.add(client)
    db.session.commit()
    return client


def test_authorize_refuse_non_baptise_par_defaut(app, db_with_users, client_factory_user):
    db, _ = db_with_users
    redirect_uri = "https://wiki.rezal-mdm.com/callback"
    _creer_client_oauth(db, "wikimines", redirect_uri)

    with client_factory_user() as client:
        r = client.get(
            "/api/oauth/authorize",
            query_string={
                "response_type": "code",
                "client_id": "wikimines",
                "redirect_uri": redirect_uri,
                "scope": "openid profile email",
            },
        )
        assert r.status_code == 404


def test_authorize_accepte_non_baptise_si_require_baptise_false(app, db_with_users, client_factory_user):
    db, _ = db_with_users
    redirect_uri = "https://piche-clicker.apps.rezal-mdm.com/api/auth/callback"
    _creer_client_oauth(db, "piche-clicker", redirect_uri, require_baptise=False)

    with client_factory_user() as client:
        r = client.get(
            "/api/oauth/authorize",
            query_string={
                "response_type": "code",
                "client_id": "piche-clicker",
                "redirect_uri": redirect_uri,
                "scope": "openid profile email",
            },
        )
        assert r.status_code == 303
        assert r.headers["Location"].startswith(f"{redirect_uri}?code=")


def test_authorize_accepte_baptise_sur_client_baptise(app, db_with_users, client_factory_admin):
    db, _ = db_with_users
    redirect_uri = "https://wiki.rezal-mdm.com/callback"
    _creer_client_oauth(db, "wikimines", redirect_uri, require_baptise=True)

    with client_factory_admin() as client:
        r = client.get(
            "/api/oauth/authorize",
            query_string={
                "response_type": "code",
                "client_id": "wikimines",
                "redirect_uri": redirect_uri,
                "scope": "openid profile email",
            },
        )
        assert r.status_code == 303
        assert r.headers["Location"].startswith(f"{redirect_uri}?code=")


def test_flux_oidc_token_et_userinfo(app, db_with_users, client_factory_admin, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rsa_key = jwk.generate_key("RSA", 2048)
    (tmp_path / "oauthkey.pem").write_bytes(rsa_key.as_pem(private=True))

    db, _ = db_with_users
    redirect_uri = "https://peertube.rezal-mdm.com/plugins/auth-openid-connect/router/code-cb"
    _creer_client_oauth(db, "peertube", redirect_uri, require_baptise=True)

    with client_factory_admin() as client:
        r_auth = client.get(
            "/api/oauth/authorize",
            query_string={
                "response_type": "code",
                "client_id": "peertube",
                "redirect_uri": redirect_uri,
                "scope": "openid profile email",
                "nonce": "test-nonce-123",
            },
        )
        assert r_auth.status_code == 303
        code = parse_qs(urlparse(r_auth.headers["Location"]).query)["code"][0]

        basic_auth = base64.b64encode(b"peertube:secret").decode("ascii")
        r_token = client.post(
            "/api/oauth/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
            },
            headers={"Authorization": f"Basic {basic_auth}"},
        )
        assert r_token.status_code == 200
        assert r_token.content_type.startswith("application/json")
        token_data = r_token.get_json()
        assert "access_token" in token_data
        assert "id_token" in token_data

        r_jwks = client.get("/api/oauth/jwks.json")
        assert r_jwks.status_code == 200
        jwks_data = r_jwks.get_json()
        assert jwks_data["keys"][0]["kid"] == "main-key"
        assert "d" not in jwks_data["keys"][0]

        public_key_set = jwk.KeySet.import_key_set(jwks_data)
        decoded = jwt.decode(token_data["id_token"], public_key_set)
        assert decoded.header["kid"] == "main-key"
        assert decoded.header["alg"] == "RS256"
        assert decoded.claims["iss"] == "https://eleves.rezal-mdm.com/api/oauth"
        assert decoded.claims["aud"] == ["peertube"]
        assert decoded.claims["nonce"] == "test-nonce-123"
        assert decoded.claims["preferred_username"] == "admin"
        assert decoded.claims["email"] == "admin@example.com"

        access_token = token_data["access_token"]
        r_userinfo = client.get("/api/oauth/userinfo", headers={"Authorization": f"Bearer {access_token}"})
        assert r_userinfo.status_code == 200
        userinfo = r_userinfo.get_json()
        assert userinfo["preferred_username"] == "admin"
        assert userinfo["email"] == "admin@example.com"
