import io

import pytest

from app.services.services_import import lire_csv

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


class TestProcessList:
    def envoyer(self, client, contenu):
        return client.post("/api/users/process_list", data={"file": (io.BytesIO(contenu), "eleves.csv")})

    def test_liste_lue(self, app, db_with_admin, client_factory_admin):
        with client_factory_admin() as admin:
            r = self.envoyer(admin, CSV.encode("utf-8-sig"))
        assert r.status_code == 200
        assert r.json == [
            {
                "nom_utilisateur": "25lefèvre",
                "prenom": "Zoé",
                "nom": "Lefèvre",
                "promotion": "25",
                "email": "zoe.lefevre@example.com",
                "cycle": "ic",
            }
        ]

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
