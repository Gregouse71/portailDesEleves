import csv
import io
import os
import re
import unicodedata
from collections import Counter, defaultdict

from sqlalchemy.exc import DataError, IntegrityError

from app import db
from app.models.models_utilisateurs import Utilisateur

LETTRE_PAR_CYCLE = {"ast": "a", "isup": "i"}
LETTRES_NON_DECOMPOSEES = str.maketrans({"œ": "oe", "æ": "ae", "ß": "ss", "ø": "o", "ł": "l", "’": "'"})


def simplifier(texte: str) -> str:
    """Met en minuscules et retire les accents : « Prénom » et « PRENOM » deviennent « prenom »"""
    texte = texte.strip().lower().translate(LETTRES_NON_DECOMPOSEES)
    return unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()


def _decoder(contenu: bytes) -> str:
    # Excel enregistre ses CSV en UTF-8 avec BOM ou en Windows-1252 selon le format choisi
    for encodage in ("utf-8-sig", "cp1252"):
        try:
            return contenu.decode(encodage)
        except UnicodeDecodeError:
            continue
    raise ValueError("Fichier illisible. Dans Excel, enregistrez-le au format « CSV UTF-8 ».")


def lire_csv(contenu: bytes, colonnes: list[str]) -> list[dict[str, str]]:
    """
    Lit un CSV séparé par des virgules ou des points-virgules, sans tenir compte des lignes vides.
    :param colonnes: Colonnes obligatoires, en minuscules et sans accents
    :return: Une ligne par dictionnaire, dont les clés sont en minuscules et sans accents
    :raises ValueError: Avec un message affichable, si le fichier est inutilisable
    """
    texte = _decoder(contenu).lstrip()
    if not texte:
        raise ValueError("Le fichier est vide.")

    entete = texte.splitlines()[0]
    separateur = ";" if entete.count(";") > entete.count(",") else ","
    try:
        lignes = list(csv.reader(io.StringIO(texte, newline=None), delimiter=separateur))
    except csv.Error:
        raise ValueError("Fichier illisible : ce n'est pas un CSV valide.")

    cles = [simplifier(titre) for titre in lignes[0]]
    manquantes = [colonne for colonne in colonnes if colonne not in cles]
    if manquantes:
        raise ValueError(
            f"Colonnes manquantes : {', '.join(manquantes)}. La première ligne doit contenir : {', '.join(colonnes)}."
        )

    resultat = []
    for ligne in lignes[1:]:
        valeurs = [valeur.strip() for valeur in ligne]
        if any(valeurs):
            valeurs += [""] * (len(cles) - len(valeurs))
            resultat.append(dict(zip(cles, valeurs)))
    if not resultat:
        raise ValueError("Le fichier ne contient aucune ligne sous les titres des colonnes.")
    return resultat


def generer_nom_utilisateur(nom: str, promotion: str, cycle: str) -> str:
    """Lettre du cycle, promotion et 8 premières lettres du nom : 25dupont, a25dupont (AST), i25dupont (ISUP)"""
    lettres = "".join(c for c in simplifier(nom) if c.isalnum())
    return LETTRE_PAR_CYCLE.get(cycle.lower(), "") + promotion + lettres[:8]


def utilisateurs_par_nom() -> dict[str, str]:
    """
    :return: « Prénom Nom » de chaque utilisateur existant, par nom d'utilisateur simplifié.
        Par défaut, MariaDB considère que « 25Lefèvre » et « 25lefevre » sont identiques.
    """
    lignes = Utilisateur.query.with_entities(Utilisateur.nom_utilisateur, Utilisateur.prenom, Utilisateur.nom)
    return {simplifier(nom_utilisateur): f"{prenom} {nom}" for nom_utilisateur, prenom, nom in lignes}


def _preparer_utilisateur(ligne: dict) -> Utilisateur:
    champs = ["nom_utilisateur", "prenom", "nom", "promotion", "email", "cycle"]
    valeurs = {champ: str(ligne.get(champ) or "").strip() for champ in champs}
    manquants = [champ for champ, valeur in valeurs.items() if not valeur]
    if manquants:
        raise ValueError(f"Champs manquants : {', '.join(manquants)}")
    if not re.fullmatch(r"[0-9]{2}", valeurs["promotion"]):
        raise ValueError(f"Promotion invalide : {valeurs['promotion']}")

    valeurs["email"] = simplifier(valeurs["email"])
    utilisateur = Utilisateur(**valeurs, mot_de_passe_en_clair="1111")
    utilisateur.mot_de_passe = "1111"  # Empecher toute connexion avant reinitialisation du mot de passe
    return utilisateur


def creer_utilisateurs(lignes: list[dict]) -> dict[str, list[dict]]:
    """
    Crée les comptes des lignes valides. Une ligne refusée n'empêche pas la création des autres.
    :param lignes: Champs de l'utilisateur, et un "id" choisi par l'appelant pour retrouver la ligne dans le bilan
    :return: {"crees": [{"id", "utilisateur_id"}], "refuses": [{"id", "raison"}]}
    """
    pris = utilisateurs_par_nom()
    occurrences = Counter(simplifier(str(ligne.get("nom_utilisateur") or "")) for ligne in lignes)
    crees, refuses = [], []
    for ligne in lignes:
        try:
            utilisateur = _preparer_utilisateur(ligne)
            nom = simplifier(utilisateur.nom_utilisateur)
            if nom in pris:
                raise ValueError(f"Déjà pris par {pris[nom]}")
            if occurrences[nom] > 1:
                raise ValueError("En double dans la liste")
            with db.session.begin_nested():
                db.session.add(utilisateur)
        except ValueError as e:
            refuses.append({"id": ligne.get("id"), "raison": str(e)})
        except (IntegrityError, DataError):
            refuses.append({"id": ligne.get("id"), "raison": "Refusé par la base de données"})
        else:
            crees.append({"id": ligne.get("id"), "utilisateur_id": utilisateur.id})
    db.session.commit()
    return {"crees": crees, "refuses": refuses}


def _cle_photo(texte: str) -> str:
    return "".join(c for c in simplifier(texte) if c.isalnum())


def associer_photos(noms_fichiers: list[str]) -> list[dict]:
    """
    Cherche l'utilisateur de chaque photo, nommée « NOM_prenom » ou avec le nom d'utilisateur.
    Les accents, majuscules, espaces et tirets sont ignorés. En cas d'homonymes, aucun n'est choisi.
    :return: Une association {"utilisateur", "probleme"} par nom de fichier, dans le même ordre
    """
    candidats_par_cle = defaultdict(set)
    for utilisateur in Utilisateur.query.filter_by(est_visible=True):
        candidats_par_cle[_cle_photo(utilisateur.nom + utilisateur.prenom)].add(utilisateur)
        candidats_par_cle[_cle_photo(utilisateur.nom_utilisateur)].add(utilisateur)

    associations = []
    for nom_fichier in noms_fichiers:
        candidats = candidats_par_cle.get(_cle_photo(os.path.splitext(nom_fichier)[0]), set())
        if len(candidats) == 1:
            (utilisateur,) = candidats
            champs = ["id", "nom_utilisateur", "prenom", "nom", "promotion", "cycle"]
            infos = {champ: getattr(utilisateur, champ) for champ in champs}
            infos["photo"] = utilisateur.get_photo_file()
            associations.append({"utilisateur": infos, "probleme": None})
        else:
            probleme = "Plusieurs élèves portent ce nom" if candidats else "Aucun élève trouvé"
            associations.append({"utilisateur": None, "probleme": probleme})
    return associations
