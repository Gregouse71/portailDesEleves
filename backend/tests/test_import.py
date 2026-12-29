import io

import pytest

from app.models.models_media import ElementMedia
from app.models.models_utilisateurs import Utilisateur
from app.services.services_import import generer_nom_utilisateur, lire_csv
from config import Config

COLONNES = ["promo", "nom", "prenom", "email", "cycle"]
CSV = "Promo,Nom,Prenom,Email,Cycle\n25,Lefèvre,Zoé,zoe.lefevre@example.com,IC\n"
ZOE = {"promo": "25", "nom": "Lefèvre", "prenom": "Zoé", "email": "zoe.lefevre@example.com", "cycle": "IC"}


class TestLireCsv:
    @pytest.mark.parametrize("encodage", ["utf-8", "utf-8-sig", "cp1252"])
    @pytest.mark.parametrize("separateur", [",", ";"])
    @pytest.mark.parametrize("fin_de_ligne", ["\n", "\r\n"])
    def test_formats(self, encodage, separateur, fin_de_ligne):
        texte = CSV.replace(",", separateur).replace("\n", fin_de_ligne)
        assert lire_csv(texte.encode(encodage), COLONNES) == [ZOE]

    def test_titres_accentues_et_ordre_libre(self):
        texte = " prénom ;NOM;Cycle;Email;PROMO\nZoé;Lefèvre;IC;zoe.lefevre@example.com;25"
        assert lire_csv(texte.encode(), COLONNES) == [ZOE]

    def test_lignes_vides_incompletes_ou_trop_longues(self):
        texte = "Promo;Nom\n;\n\n25\n25; Martin ;en trop\n"
        assert lire_csv(texte.encode(), ["promo", "nom"]) == [
            {"promo": "25", "nom": ""},
            {"promo": "25", "nom": "Martin"},
        ]

    def test_separateur_entre_guillemets(self):
        assert lire_csv(b'Promo,Nom\n25,"Martin, Junior"', ["promo", "nom"])[0]["nom"] == "Martin, Junior"

    @pytest.mark.parametrize(
        "contenu, message",
        [
            (b"", "vide"),
            (b"\xef\xbb\xbf \n", "vide"),
            (b"Promo,Nom\n", "aucune ligne"),
            (b"Promo,Prenom\n25,Zoe", "Colonnes manquantes : nom. "),
            (b"PK\x03\x04\x81\x8d\x8f", "illisible"),
        ],
    )
    def test_fichier_inutilisable(self, contenu, message):
        with pytest.raises(ValueError, match=message):
            lire_csv(contenu, ["promo", "nom"])


class TestNomUtilisateur:
    @pytest.mark.parametrize(
        "nom, cycle, attendu",
        [
            ("Dupont", "ic", "25dupont"),
            ("Dupont", "AST", "a25dupont"),
            ("Dupont", "isup", "i25dupont"),
            ("Dupont", "vs", "25dupont"),
            ("Dupont", "ev", "25dupont"),
            ("Dupont", "de", "25dupont"),
            ("Lefèvre", "ic", "25lefevre"),
            ("Dupont-Moreau", "ic", "25dupontmo"),
            ("De La Tour", "ic", "25delatour"),
            ("O’Brien", "ic", "25obrien"),
            ("Lebœuf", "ic", "25leboeuf"),
        ],
    )
    def test_generation(self, nom, cycle, attendu):
        assert generer_nom_utilisateur(nom, "25", cycle) == attendu


class TestProcessList:
    def envoyer(self, client, contenu):
        return client.post("/api/users/process_list", data={"file": (io.BytesIO(contenu), "eleves.csv")})

    def test_liste_lue(self, app, db_with_admin, client_factory_admin):
        with client_factory_admin() as admin:
            r = self.envoyer(admin, CSV.encode("utf-8-sig"))
        assert r.status_code == 200
        assert r.json == [
            {
                "nom_utilisateur": "25lefevre",
                "pris_par": None,
                "prenom": "Zoé",
                "nom": "Lefèvre",
                "promotion": "25",
                "email": "zoe.lefevre@example.com",
                "cycle": "ic",
            }
        ]

    @pytest.mark.parametrize("titre", ["Nom_utilisateur", "Nom d'utilisateur", "Nom d’utilisateur"])
    def test_nom_du_csv_prioritaire(self, app, db_with_admin, client_factory_admin, titre):
        contenu = f"{titre};Promo;Nom;Prenom;Email;Cycle\nzoe25;25;Martin;Zoé;z@example.com;IC\n;25;Petit;Luc;l@example.com;AST"
        with client_factory_admin() as admin:
            r = self.envoyer(admin, contenu.encode())
        assert [u["nom_utilisateur"] for u in r.json] == ["zoe25", "a25petit"]

    def test_nom_deja_pris(self, app, db_with_users, client_factory_admin):
        contenu = b"Promo,Nom,Prenom,Email,Cycle\n23,Imb\xc3\xa9rt,Zoe,z@example.com,IC\n24,Imbert,Luc,l@example.com,IC"
        with client_factory_admin() as admin:
            r = self.envoyer(admin, contenu)
        assert [u["pris_par"] for u in r.json] == ["Jules Imbert", None]

    def test_accents_des_emails_retires(self, app, db_with_admin, client_factory_admin):
        contenu = "Promo,Nom,Prenom,Email,Cycle\n25,Lefèvre,Zoé,Zoé.Lefèvre-Nuñez@example.com,IC"
        with client_factory_admin() as admin:
            r = self.envoyer(admin, contenu.encode())
        assert r.json[0]["email"] == "zoe.lefevre-nunez@example.com"
        assert (r.json[0]["prenom"], r.json[0]["nom"]) == ("Zoé", "Lefèvre")

    def test_colonne_manquante(self, app, db_with_admin, client_factory_admin):
        with client_factory_admin() as admin:
            r = self.envoyer(admin, b"Promo,Nom,Prenom,Email\n25,Martin,Zoe,zoe@example.com")
        assert r.status_code == 400
        assert "Colonnes manquantes : cycle." in r.json["message"]

    def test_sans_fichier(self, app, db_with_admin, client_factory_admin):
        with client_factory_admin() as admin:
            r = admin.post("/api/users/process_list")
        assert r.status_code == 400
        assert r.json["message"]

    def test_reserve_aux_superutilisateurs(self, app, db_with_users, client_factory_user_win):
        with client_factory_user_win() as eleve:
            assert self.envoyer(eleve, CSV.encode()).status_code == 403


class TestCreateBulk:
    ELEVE = {"prenom": "Zoé", "nom": "Martin", "promotion": "25", "email": "zoé@example.com", "cycle": "ic"}

    def creer(self, client_factory, *lignes):
        liste = [{**self.ELEVE, "id": i, **ligne} for i, ligne in enumerate(lignes)]
        with client_factory() as client:
            return client.post("/api/users/create_bulk", json={"list": liste})

    def test_creation(self, app, db_with_users, client_factory_admin):
        r = self.creer(client_factory_admin, {"nom_utilisateur": "25martin"}, {"nom_utilisateur": "25martin2"})
        assert r.status_code == 200
        assert r.json["refuses"] == []
        crees = Utilisateur.query.filter(Utilisateur.nom_utilisateur.like("25martin%")).all()
        assert r.json["crees"] == [{"id": i, "utilisateur_id": u.id} for i, u in enumerate(crees)]
        assert [(u.email, u.prenom, u.mot_de_passe) for u in crees] == [("zoe@example.com", "Zoé", "1111")] * 2

    @pytest.mark.parametrize(
        "ligne, raison",
        [
            ({"nom_utilisateur": "23Imbért"}, "Déjà pris par Jules Imbert"),
            ({"nom": " ", "cycle": None}, "Champs manquants : nom, cycle"),
            ({"promotion": "2025"}, "Promotion invalide : 2025"),
            ({"email": "zoe"}, "Mail invalide"),
            ({"cycle": "icc"}, "Cycle invalide"),
            ({"nom": "Martin😀"}, "Nom de famille invalide"),
        ],
    )
    def test_ligne_refusee_sans_bloquer_les_autres(self, app, db_with_users, client_factory_admin, ligne, raison):
        avant = Utilisateur.query.count()
        lignes = [
            {"nom_utilisateur": "25avant"},
            {"nom_utilisateur": "25refus", **ligne},
            {"nom_utilisateur": "25apres"},
        ]
        r = self.creer(client_factory_admin, *lignes)
        assert r.status_code == 200
        assert [c["id"] for c in r.json["crees"]] == [0, 2]
        assert [c["id"] for c in r.json["refuses"]] == [1]
        assert raison in r.json["refuses"][0]["raison"]
        assert Utilisateur.query.count() == avant + 2

    def test_doublons_de_la_liste_tous_refuses(self, app, db_with_users, client_factory_admin):
        r = self.creer(client_factory_admin, *({"nom_utilisateur": n} for n in ["25martin", "25Martin", "25petit"]))
        assert [c["id"] for c in r.json["crees"]] == [2]
        assert [c["raison"] for c in r.json["refuses"]] == ["En double dans la liste"] * 2

    def test_refus_de_la_base(self, app, db_with_users, client_factory_admin, monkeypatch):
        """Compte créé par quelqu'un d'autre entre la vérification et l'enregistrement"""
        monkeypatch.setattr("app.services.services_import.utilisateurs_par_nom", dict)
        r = self.creer(client_factory_admin, *({"nom_utilisateur": n} for n in ["25avant", "23imbert", "25apres"]))
        assert [c["id"] for c in r.json["crees"]] == [0, 2]
        assert r.json["refuses"] == [{"id": 1, "raison": "Refusé par la base de données"}]
        assert Utilisateur.query.filter(Utilisateur.nom_utilisateur.in_(["25avant", "25apres"])).count() == 2

    def test_liste_vide(self, app, db_with_admin, client_factory_admin):
        r = self.creer(client_factory_admin)
        assert r.status_code == 400
        assert r.json["message"]

    def test_reserve_aux_superutilisateurs(self, app, db_with_users, client_factory_user_win):
        assert self.creer(client_factory_user_win, {"nom_utilisateur": "25martin"}).status_code == 403


class TestPhotos:
    @pytest.fixture()
    def eleves(self, app, db_with_users):
        """Deux homonymes (Jean Dupont), et un nom composé avec accents"""
        db, _ = db_with_users
        for nom_utilisateur, prenom, nom in [
            ("24dupont", "Jean", "Dupont"),
            ("25dupont", "Jean", "Dupont"),
            ("a25delatour", "Jean-Noël", "De La Tour"),
        ]:
            db.session.add(Utilisateur(nom_utilisateur, prenom, nom, "25", "a@example.com", "ic", "1234"))
        db.session.commit()

    def associer(self, client_factory, *noms):
        with client_factory() as client:
            return client.post("/api/users/associer_photos", json={"noms": noms})

    @pytest.mark.parametrize(
        "nom_fichier, attendu",
        [
            ("IMBERT_jules.jpg", "23imbert"),
            ("Imbért jules.JPEG", "23imbert"),
            ("23imbert.png", "23imbert"),
            ("DE LA TOUR_jean noel.jpg", "a25delatour"),
            ("25dupont.jpg", "25dupont"),
        ],
    )
    def test_eleve_trouve(self, eleves, client_factory_admin, nom_fichier, attendu):
        (association,) = self.associer(client_factory_admin, nom_fichier).json
        assert association["utilisateur"]["nom_utilisateur"] == attendu
        assert association["probleme"] is None

    def test_eleve_non_devine(self, eleves, client_factory_admin):
        r = self.associer(client_factory_admin, "DUPONT_jean.jpg", "IMG_12.jpg", "???.jpg")
        assert [a["utilisateur"] for a in r.json] == [None] * 3
        assert [a["probleme"] for a in r.json] == ["Plusieurs élèves portent ce nom"] + ["Aucun élève trouvé"] * 2

    def envoyer(self, client_factory, user_id, nom_fichier="IMBERT_jules.jpg"):
        with client_factory() as client:
            return client.post(
                f"/api/users/{user_id}/photo_profil", data={"photo": (io.BytesIO(b"image"), nom_fichier)}
            )

    def test_envoi(self, app, db_with_users, client_factory_admin, monkeypatch, tmp_path):
        monkeypatch.setattr(Config, "UPLOAD_BASE_FOLDER", str(tmp_path))
        jules = Utilisateur.query.filter_by(nom_utilisateur="23imbert").one()
        r = self.envoyer(client_factory_admin, jules.id)
        assert r.status_code == 200
        assert jules.get_photo_file() == r.json["photo"]
        assert (tmp_path / r.json["photo"]).read_bytes() == b"image"
        media = ElementMedia.query.get(jules.photo_id)
        assert media.protege
        assert media.utilisateur_id == jules.id

    def test_envoi_refuse(self, app, db_with_users, client_factory_admin):
        jules = Utilisateur.query.filter_by(nom_utilisateur="23imbert").one()
        r = self.envoyer(client_factory_admin, jules.id, "photo.heic")
        assert r.status_code == 400
        assert "Format non accepté" in r.json["message"]
        assert jules.photo_id is None
        assert self.envoyer(client_factory_admin, 9999).status_code == 404

    def test_reserve_aux_superutilisateurs(self, app, db_with_users, client_factory_user_win):
        assert self.associer(client_factory_user_win, "IMBERT_jules.jpg").status_code == 403
        assert self.envoyer(client_factory_user_win, 1).status_code == 403
