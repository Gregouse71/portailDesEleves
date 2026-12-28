import csv
import io
import unicodedata
from collections import Counter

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


def noms_utilisateur_en_double(noms_utilisateur: list[str]) -> list[str]:
    """Noms présents plusieurs fois dans la liste, ou déjà pris en base"""
    pris = utilisateurs_par_nom()
    occurrences = Counter(simplifier(nom) for nom in noms_utilisateur)
    return sorted({nom for nom in noms_utilisateur if occurrences[simplifier(nom)] > 1 or simplifier(nom) in pris})
