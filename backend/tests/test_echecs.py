import chess
import pytest
from flask import g
from app import db
from app.models.models_echecs import EchecsElo, EchecsPartie
from app.services.services_echecs import signaler_temps_ecoule, sq_vers_idx
from unittest.mock import patch


# Coup fictif retourné par le mock Stockfish à chaque appel de l'IA
_COUP_IA = chess.Move.from_uci("g8f6")

# Décorateurs communs à tous les tests IA :
#   1. shutil.which   → chemin (Stockfish "trouvé" dans le PATH)
#   2. _stockfish     → coup fictif (pas de vrai processus)
#   3. gevent.spawn   → no-op  (pas de greenlet en arrière-plan)
_IA_PATCHES = [
    patch("app.services.services_echecs.shutil.which", return_value="/usr/bin/stockfish"),
    patch("app.services.services_echecs._stockfish", return_value=_COUP_IA),
    patch("app.services.services_echecs.gevent.spawn"),
]


def _apply_ia_patches(fn):
    """Applique les trois patches IA sur une méthode de test."""
    for p in reversed(_IA_PATCHES):
        fn = p(fn)
    return fn


@pytest.fixture()
def joueur(app):
    """
    Connecte un utilisateur et renvoie son client, utilisable en alternance avec d'autres.
    La fixture app garde un contexte ouvert : sans cela, flask-login réutiliserait
    l'utilisateur de la requête précédente, mis en cache dans g.
    """

    def _connecter(nom_utilisateur):
        client = app.test_client()
        ouvrir = client.open

        def open_sans_cache(*args, **kwargs):
            g.pop("_login_user", None)
            return ouvrir(*args, **kwargs)

        client.open = open_sans_cache
        r = client.post("/api/login/connexion", json={"username": nom_utilisateur, "password": "1234"})
        assert r.status_code == 200
        return client

    return _connecter


def lancer_partie(blanc, noir, **defi):
    """Crée une partie entre deux clients et renvoie son id."""
    r = blanc.post("/api/echecs/defis", json={"mode": "humain", **defi})
    assert r.status_code == 201, r.json
    # shuffle neutralisé : le créateur du défi a les blancs
    with patch("app.services.services_echecs.random.shuffle"):
        r = noir.post(f"/api/echecs/defis/{r.json['defi_id']}/accepter")
    assert r.status_code == 201, r.json
    return r.json["partie_id"]


def jouer(blanc, noir, partie_id, coups):
    """Joue une suite de coups UCI ("e2e4 e7e5 ...") et renvoie le dernier état."""
    url = f"/api/echecs/parties/{partie_id}"
    etat = blanc.get(url).json
    for uci in coups.split():
        coup = chess.Move.from_uci(uci)
        data = {"de": sq_vers_idx(coup.from_square), "vers": sq_vers_idx(coup.to_square)}
        if coup.promotion:
            data["promotion"] = chess.piece_symbol(coup.promotion)
        r = (blanc if etat["trait"] == "blanc" else noir).put(url, json=data)
        assert r.status_code == 200, (uci, r.json)
        etat = r.json
    return etat


@pytest.fixture()
def horloge():
    """Horloge manuelle : horloge.avancer(secondes)."""

    class Horloge:
        ms = 1_800_000_000_000

        def avancer(self, secondes):
            self.ms += int(secondes * 1000)

    h = Horloge()
    with patch("app.services.services_echecs._maintenant_ms", side_effect=lambda: h.ms):
        yield h


class TestEchecs:
    @_apply_ia_patches
    def test_creer_partie_ia(self, mock_spawn, mock_sf, mock_exists, app, db_with_users, client_factory_user_win):
        """Lance une partie contre l'IA et vérifie l'état initial."""
        with client_factory_user_win() as client:
            response = client.post("/api/echecs/defis", json={"mode": "ia"})
            assert response.status_code == 201
            data = response.json
            assert "partie_id" in data

            partie_id = data["partie_id"]
            response2 = client.get(f"/api/echecs/parties/{partie_id}")
            assert response2.status_code == 200
            partie = response2.json
            assert partie["statut"] in ("en_cours", "echec")
            assert partie["mode"] == "ia"
            assert "plateau" in partie
            assert "trait" in partie

    @_apply_ia_patches
    def test_coups_legaux(self, mock_spawn, mock_sf, mock_exists, app, db_with_users, client_factory_user_win):
        with client_factory_user_win() as client:
            with patch("app.services.services_echecs.random.random", return_value=0.1):
                # 0.1 < 0.5 → joueur blanc, IA noire
                r = client.post("/api/echecs/defis", json={"mode": "ia"})
            partie_id = r.json["partie_id"]

            r2 = client.get(f"/api/echecs/parties/{partie_id}/coups_legaux?case=52")
            assert r2.status_code == 200
            assert sorted(r2.json["coups"]) == sorted([44, 36])  # e3 et e4

    @_apply_ia_patches
    def test_jouer_coup_illegal(self, mock_spawn, mock_sf, mock_exists, app, db_with_users, client_factory_user_win):
        """Un coup illégal doit retourner une erreur."""
        with client_factory_user_win() as client:
            with patch("app.services.services_echecs.random.random", return_value=0.1):
                # joueur blanc garanti
                r = client.post("/api/echecs/defis", json={"mode": "ia"})
            partie_id = r.json["partie_id"]

            partie = client.get(f"/api/echecs/parties/{partie_id}").json
            if partie["trait"] == "blanc":
                # Essayer de jouer de e2 vers e5 (illégal)
                r2 = client.put(f"/api/echecs/parties/{partie_id}", json={"de": 52, "vers": 28})
                assert r2.status_code == 400
                assert "erreur" in r2.json

    @_apply_ia_patches
    def test_jouer_coup_legal(self, mock_spawn, mock_sf, mock_exists, app, db_with_users, client_factory_user_win):
        """e2->e4 doit changer l'état de la partie."""
        with client_factory_user_win() as client:
            with patch("app.services.services_echecs.random.random", return_value=0.1):
                # joueur blanc garanti
                r = client.post("/api/echecs/defis", json={"mode": "ia"})
            partie_id = r.json["partie_id"]

            r2 = client.put(f"/api/echecs/parties/{partie_id}", json={"de": 52, "vers": 36})
            assert r2.status_code == 200
            assert r2.json["dernier_coup"] == "e2e4"
            assert r2.json["plateau"]["36"]["piece"] == "P"

    @_apply_ia_patches
    def test_abandonner(self, mock_spawn, mock_sf, mock_exists, app, db_with_users, client_factory_user_win):
        """Abandonner doit terminer la partie."""
        with client_factory_user_win() as client:
            r = client.post("/api/echecs/defis", json={"mode": "ia"})
            partie_id = r.json["partie_id"]

            r2 = client.post(f"/api/echecs/parties/{partie_id}/abandonner")
            assert r2.status_code == 200
            assert r2.json["statut"] == "mat"
            assert r2.json["gagnant"] in ("blanc", "noir")

    @_apply_ia_patches
    def test_elo_mis_a_jour_apres_partie(
        self, mock_spawn, mock_sf, mock_exists, app, db_with_users, client_factory_user_win
    ):
        """L'ELO doit être mis à jour après une partie terminée."""
        with client_factory_user_win() as client:
            response_me = client.get("/api/login/current_user_id")
            user_id = response_me.json["id_utilisateur"]

            r = client.post("/api/echecs/defis", json={"mode": "ia"})
            partie_id = r.json["partie_id"]

            # Abandonner pour terminer rapidement
            client.post(f"/api/echecs/parties/{partie_id}/abandonner")

            with app.app_context():
                elo = EchecsElo.query.filter_by(utilisateur_id=user_id).first()
                assert elo is not None
                assert elo.nb_parties == 1
                assert elo.rating != 1500  # le rating a changé

    def test_defi_humain(self, app, db_with_users, client_factory_user_win, client_factory_user_lose):
        """Créer et accepter un défi humain doit créer une partie."""
        with client_factory_user_win() as client1:
            r = client1.post("/api/echecs/defis", json={"mode": "humain"})
            assert r.status_code == 201
            defi_id = r.json["defi_id"]

        with client_factory_user_lose() as client2:
            r2 = client2.post(f"/api/echecs/defis/{defi_id}/accepter")
            assert r2.status_code == 201
            assert "partie_id" in r2.json

    def test_nulle_reservee_aux_joueurs(self, app, db_with_users, joueur):
        """Un spectateur ne peut pas accepter une nulle, ni un joueur après la fin de la partie."""
        blanc, noir, spectateur = joueur("23fruchard"), joueur("23imbert"), joueur("admin")
        url = f"/api/echecs/parties/{lancer_partie(blanc, noir)}"

        assert blanc.post(f"{url}/proposer_nulle").status_code == 200
        assert spectateur.post(f"{url}/accepter_nulle").status_code == 400
        assert blanc.get(url).json["statut"] == "en_cours"

        assert blanc.post(f"{url}/abandonner").status_code == 200
        assert noir.post(f"{url}/accepter_nulle").status_code == 400
        assert blanc.get(url).json["gagnant"] == "noir"

    def test_nulle_caduque_apres_un_coup(self, app, db_with_users, joueur):
        """Si l'adversaire joue au lieu d'accepter, la proposition de nulle disparaît."""
        blanc, noir = joueur("23fruchard"), joueur("23imbert")
        url = f"/api/echecs/parties/{lancer_partie(blanc, noir)}"

        blanc.put(url, json={"de": 52, "vers": 36})
        blanc.post(f"{url}/proposer_nulle")
        assert blanc.get(url).json["nulle_proposee_par"] is not None
        noir.put(url, json={"de": 12, "vers": 28})
        assert blanc.get(url).json["nulle_proposee_par"] is None

    def test_elo_affiche_sans_partie_classee(self, app, db_with_users, joueur):
        """Un joueur sans partie classée est affiché avec l'ELO dont il partira réellement."""
        blanc, noir = joueur("23fruchard"), joueur("23imbert")
        partie = blanc.get(f"/api/echecs/parties/{lancer_partie(blanc, noir)}").json
        assert (partie["elo_blanc"], partie["elo_noir"]) == (1500, 1500)

    def test_bilan_materiel(self, app, db_with_users, joueur):
        """Prises normales, en passant et promotion."""
        blanc, noir = joueur("23fruchard"), joueur("23imbert")
        partie_id = lancer_partie(blanc, noir)

        # exd5 puis Dxd5 : un pion partout
        etat = jouer(blanc, noir, partie_id, "e2e4 d7d5 e4d5 d8d5")
        assert etat["materiel"] == {"prises_blanc": ["p"], "prises_noir": ["P"], "avantage": 0}

        # Cc3xd5 : les blancs gagnent la dame
        etat = jouer(blanc, noir, partie_id, "b1c3 a7a6 c3d5")
        assert etat["materiel"] == {"prises_blanc": ["q", "p"], "prises_noir": ["P"], "avantage": 9}

    def test_bilan_materiel_en_passant_et_promotion(self, app, db_with_users, joueur):
        blanc, noir = joueur("23fruchard"), joueur("23imbert")
        partie_id = lancer_partie(blanc, noir)

        etat = jouer(blanc, noir, partie_id, "e2e4 a7a6 e4e5 d7d5 e5d6")
        assert etat["materiel"] == {"prises_blanc": ["p"], "prises_noir": [], "avantage": 1}

        # Le pion prend c7, puis b8 en se promouvant : aucun pion blanc n'est compté comme pris
        etat = jouer(blanc, noir, partie_id, "a6a5 d6c7 a5a4 c7b8q")
        assert etat["materiel"] == {"prises_blanc": ["n", "p", "p"], "prises_noir": [], "avantage": 13}

    def test_une_seule_partie_par_adversaire(self, app, db_with_users, joueur):
        """Plusieurs parties en parallèle, mais pas deux contre la même personne."""
        achille, jules, admin = joueur("23fruchard"), joueur("23imbert"), joueur("admin")
        partie_id = lancer_partie(achille, jules)

        # Un défi ouvert reste possible : c'est l'adversaire déjà occupé qui ne peut pas l'accepter
        defi_id = achille.post("/api/echecs/defis", json={"mode": "humain"}).json["defi_id"]
        assert jules.get("/api/echecs/defis").json["ouverts"][0]["bloque"] is True
        r = jules.post(f"/api/echecs/defis/{defi_id}/accepter")
        assert r.status_code == 400
        assert "déjà une partie en cours" in r.json["erreur"]
        # Un défi ciblé est refusé dès sa création
        r = jules.post("/api/echecs/defis", json={"mode": "humain", "pseudo_adversaire": "23fruchard"})
        assert r.status_code == 400

        # Quelqu'un d'autre peut l'accepter
        assert admin.get("/api/echecs/defis").json["ouverts"][0]["bloque"] is False
        assert admin.post(f"/api/echecs/defis/{defi_id}/accepter").status_code == 201
        parties = achille.get("/api/echecs/defis").json["parties"]
        assert {p["adversaire_pseudo"] for p in parties} == {"23imbert", "admin"}

        # Une fois la partie terminée, on peut rejouer contre le même adversaire
        jules.post(f"/api/echecs/parties/{partie_id}/abandonner")
        lancer_partie(achille, jules)

    def test_mon_tour_dans_la_liste(self, app, db_with_users, joueur):
        blanc, noir = joueur("23fruchard"), joueur("23imbert")
        partie_id = lancer_partie(blanc, noir)
        assert blanc.get("/api/echecs/defis").json["parties"][0]["mon_tour"] is True
        jouer(blanc, noir, partie_id, "e2e4")
        assert blanc.get("/api/echecs/defis").json["parties"][0]["mon_tour"] is False
        assert noir.get("/api/echecs/defis").json["parties"][0]["mon_tour"] is True

    @_apply_ia_patches
    def test_une_seule_partie_contre_ia(self, mock_spawn, mock_sf, mock_exists, app, db_with_users, joueur):
        achille = joueur("23fruchard")
        partie_id = achille.post("/api/echecs/defis", json={"mode": "ia"}).json["partie_id"]
        assert achille.post("/api/echecs/defis", json={"mode": "ia"}).status_code == 400
        achille.post(f"/api/echecs/parties/{partie_id}/abandonner")
        assert achille.post("/api/echecs/defis", json={"mode": "ia"}).status_code == 201


class TestStats:
    def test_stats(self, app, db_with_users, joueur):
        achille, jules = joueur("23fruchard"), joueur("23imbert")
        id_achille = achille.get("/api/login/current_user_id").json["id_utilisateur"]
        url = f"/api/echecs/stats/{id_achille}"

        vide = achille.get(url).json
        assert (vide["elo"], vide["elo_max"], vide["historique"]) == (None, None, [])

        # Une victoire avec les blancs, puis une défaite avec les noirs, puis une partie en cours
        jules.post(f"/api/echecs/parties/{lancer_partie(achille, jules)}/abandonner")
        achille.post(f"/api/echecs/parties/{lancer_partie(jules, achille)}/abandonner")
        lancer_partie(achille, jules)

        # Consultables par les autres élèves
        stats = jules.get(url).json
        assert stats["bilan"]["total"] == {"victoire": 1, "nulle": 0, "defaite": 1}
        assert stats["bilan"]["blanc"] == {"victoire": 1, "nulle": 0, "defaite": 0}
        assert stats["bilan"]["noir"] == {"victoire": 0, "nulle": 0, "defaite": 1}
        assert stats["bilan"]["ia"] == {"victoire": 0, "nulle": 0, "defaite": 0}
        assert stats["elo"] is not None
        # ELO encore trop incertain : ni courbe ni record
        assert (stats["elo_max"], stats["historique"]) == (None, [])

    @pytest.mark.parametrize("rd_enregistre", [True, False])
    def test_courbe_sans_les_premieres_parties(self, app, db_with_users, joueur, rd_enregistre):
        """La courbe commence quand le joueur devient classé, même pour les parties sans RD enregistré."""
        achille, jules = joueur("23fruchard"), joueur("23imbert")
        id_achille = achille.get("/api/login/current_user_id").json["id_utilisateur"]
        rds = []
        for i in range(12):
            perdant = jules if i % 2 else achille
            perdant.post(f"/api/echecs/parties/{lancer_partie(achille, jules)}/abandonner")
            rds.append(EchecsElo.query.filter_by(utilisateur_id=id_achille).first().rd)
        nb_classees = sum(rd <= 150 for rd in rds)
        assert 0 < nb_classees < 12

        if not rd_enregistre:
            for p in EchecsPartie.query.all():
                p.elo_variation = {
                    cle: {"avant": v["avant"], "apres": v["apres"]} for cle, v in p.elo_variation.items()
                }
            db.session.commit()

        stats = achille.get(f"/api/echecs/stats/{id_achille}").json
        ecart = abs(len(stats["historique"]) - nb_classees)
        assert ecart == 0 if rd_enregistre else ecart <= 1  # recalcul approché
        assert stats["historique"][-1]["elo"] == stats["elo"]
        assert stats["elo_max"] == max(h["elo"] for h in stats["historique"])

    def test_stats_utilisateur_inconnu(self, app, db_with_users, joueur):
        assert joueur("admin").get("/api/echecs/stats/9999").status_code == 404


class TestPendule:
    def test_sans_cadence(self, app, db_with_users, joueur, horloge):
        blanc, noir = joueur("23fruchard"), joueur("23imbert")
        partie_id = lancer_partie(blanc, noir)
        horloge.avancer(30 * 24 * 3600)
        etat = jouer(blanc, noir, partie_id, "e2e4")
        assert etat["horloge"] is None
        assert etat["statut"] == "en_cours"

    def test_cadence_inconnue(self, app, db_with_users, joueur):
        r = joueur("23fruchard").post("/api/echecs/defis", json={"mode": "humain", "cadence": "0+0"})
        assert r.status_code == 400

    def test_decompte_et_increment(self, app, db_with_users, joueur, horloge):
        blanc, noir = joueur("23fruchard"), joueur("23imbert")
        partie_id = lancer_partie(blanc, noir, cadence="3+2")

        # Les premiers coups ne coûtent rien et ne rapportent rien
        horloge.avancer(10)
        jouer(blanc, noir, partie_id, "e2e4")
        horloge.avancer(10)
        etat = jouer(blanc, noir, partie_id, "e7e5")
        assert etat["horloge"] == {
            "blanc_ms": 180_000,
            "noir_ms": 180_000,
            "en_marche": "blanc",
            "premier_coup_ms": None,
        }

        horloge.avancer(7)
        assert blanc.get(f"/api/echecs/parties/{partie_id}").json["horloge"]["blanc_ms"] == 173_000
        etat = jouer(blanc, noir, partie_id, "g1f3")
        assert etat["horloge"]["blanc_ms"] == 175_000  # - 7 s + 2 s
        assert etat["horloge"]["noir_ms"] == 180_000
        assert etat["horloge"]["en_marche"] == "noir"

    def test_perte_au_temps(self, app, db_with_users, joueur, horloge):
        blanc, noir = joueur("23fruchard"), joueur("23imbert")
        partie_id = lancer_partie(blanc, noir, cadence="1+0")
        jouer(blanc, noir, partie_id, "e2e4 e7e5")

        # Le coup arrive après la chute du drapeau : il n'est pas joué
        horloge.avancer(60)
        etat = blanc.put(f"/api/echecs/parties/{partie_id}", json={"de": 62, "vers": 45}).json
        assert (etat["statut"], etat["gagnant"], etat["raison_fin"]) == ("mat", "noir", "temps")
        assert etat["dernier_coup"] == "e7e5"
        assert etat["horloge"]["blanc_ms"] == 0
        assert etat["horloge"]["en_marche"] is None
        assert etat["elo_variation"] is not None

    def test_temps_verifie_par_le_navigateur(self, app, db_with_users, joueur, horloge):
        blanc, noir = joueur("23fruchard"), joueur("23imbert")
        partie_id = lancer_partie(blanc, noir, cadence="1+0")
        jouer(blanc, noir, partie_id, "e2e4 e7e5")

        # Un navigateur en avance ne peut pas faire perdre quelqu'un
        horloge.avancer(59.9)
        assert signaler_temps_ecoule(partie_id)["statut"] == "en_cours"
        horloge.avancer(0.1)
        assert signaler_temps_ecoule(partie_id)["gagnant"] == "noir"

    def test_temps_ecoule_materiel_insuffisant(self, app, db_with_users, joueur, horloge):
        """Pas de victoire au temps avec un roi seul."""
        blanc, noir = joueur("23fruchard"), joueur("23imbert")
        partie_id = lancer_partie(blanc, noir, cadence="1+0")
        jouer(blanc, noir, partie_id, "e2e4 e7e5")
        EchecsPartie.query.filter_by(id=partie_id).update({"fen": "4k3/8/8/8/8/8/8/Q3K3 w - - 0 60"})

        horloge.avancer(61)
        etat = signaler_temps_ecoule(partie_id)
        assert (etat["statut"], etat["gagnant"], etat["raison_fin"]) == ("pat", None, "temps")

    def test_annulee_sans_premier_coup(self, app, db_with_users, joueur, horloge):
        """Adversaire absent : la partie est annulée, sans effet sur l'ELO."""
        blanc, noir = joueur("23fruchard"), joueur("23imbert")
        partie_id = lancer_partie(blanc, noir, cadence="5+0")
        jouer(blanc, noir, partie_id, "e2e4")
        horloge.avancer(60)

        # Ouvrir le lobby suffit à constater l'annulation
        assert blanc.get("/api/echecs/defis").json["parties"] == []
        etat = blanc.get(f"/api/echecs/parties/{partie_id}").json
        assert etat["statut"] == "annulee"
        assert etat["elo_variation"] is None
        assert EchecsElo.query.count() == 0

    def test_pendule_arretee_en_fin_de_partie(self, app, db_with_users, joueur, horloge):
        blanc, noir = joueur("23fruchard"), joueur("23imbert")
        partie_id = lancer_partie(blanc, noir, cadence="5+0")
        jouer(blanc, noir, partie_id, "e2e4 e7e5")
        horloge.avancer(20)
        noir.post(f"/api/echecs/parties/{partie_id}/abandonner")
        horloge.avancer(1000)
        etat = signaler_temps_ecoule(partie_id)
        assert (etat["gagnant"], etat["raison_fin"]) == ("blanc", "abandon")
        assert (etat["horloge"]["blanc_ms"], etat["horloge"]["noir_ms"]) == (280_000, 300_000)

    def test_cohabitation_avec_et_sans_pendule(self, app, db_with_users, joueur, horloge):
        """Une partie sans pendule n'empêche pas d'en jouer une à la pendule, mais une seule de ces dernières."""
        achille, jules, admin = joueur("23fruchard"), joueur("23imbert"), joueur("admin")
        lancer_partie(achille, jules)
        defi_admin = admin.post("/api/echecs/defis", json={"mode": "humain", "cadence": "3+2"}).json["defi_id"]
        lancer_partie(achille, jules, cadence="5+0")

        assert achille.post("/api/echecs/defis", json={"mode": "humain", "cadence": "5+0"}).status_code == 400
        assert achille.post(f"/api/echecs/defis/{defi_admin}/accepter").status_code == 400
        assert achille.get("/api/echecs/defis").json["ouverts"][0]["bloque"] is True
        assert [p["cadence"] for p in achille.get("/api/echecs/defis").json["parties"]] == ["5+0", None]
