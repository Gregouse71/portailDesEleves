import csv
import io
import unicodedata


def _cle_colonne(texte: str) -> str:
    """« Prénom » et « PRENOM » désignent la même colonne"""
    return unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode().strip().lower()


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

    cles = [_cle_colonne(titre) for titre in lignes[0]]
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
