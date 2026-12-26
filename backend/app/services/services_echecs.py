import math
import os
import random
import time
import gevent
import chess
from datetime import datetime, timedelta, timezone
from stockfish import Stockfish
import shutil
from gevent import Timeout

from app import db
from app.models.models_echecs import EchecsDefi, EchecsPartie, EchecsElo

STOCKFISH_PATH = "stockfish"
EXPIRY_DEFIS = timedelta(minutes=30)


# ── Pour les sockets ──────────────────────────────────────────────────────────

ROOM = lambda partie_id: f"echecs_{partie_id}"
ROOM_LOBBY = "echecs_lobby"
ROOM_JOUEUR = lambda utilisateur_id: f"echecs_joueur_{utilisateur_id}"  # un joueur présent dans le lobby


def _emettre_etat(sio, partie_id: int):
    if sio:
        sio.emit("echecs_etat", get_partie(partie_id), room=ROOM(partie_id))


def _emettre_lobby(sio):
    if sio:
        sio.emit("echecs_lobby_maj", room=ROOM_LOBBY)


def _signaler_tour(sio, partie: EchecsPartie, utilisateur_id: int):
    """Après un coup, rafraîchit le lobby de l'adversaire s'il s'y trouve, pour lui indiquer que c'est à lui."""
    if sio and partie.mode == "humain":
        adversaire_id = partie.noir_id if partie.blanc_id == utilisateur_id else partie.blanc_id
        sio.emit("echecs_lobby_maj", room=ROOM_JOUEUR(adversaire_id))


# ── Verrous ───────────────────────────────────────────────────────────────────


def _verrouiller(modele, id_ligne: int, joueurs=()):
    """
    Relit une ligne en la verrouillant jusqu'au prochain commit, pour que deux actions simultanées
    (deux acceptations, un coup et une chute de drapeau…) se suivent au lieu de se croiser.
    joueurs : ids à verrouiller aussi, quand l'action dépend de leurs autres parties.
    """
    # Transaction neuve : sinon MariaDB refuse le verrou si la ligne a changé depuis sa première lecture (erreur 1020)
    db.session.commit()
    if joueurs:
        from app.models import Utilisateur

        # Toujours dans le même ordre, pour que deux requêtes ne s'attendent pas mutuellement
        db.session.query(Utilisateur.id).filter(Utilisateur.id.in_(joueurs)).order_by(
            Utilisateur.id
        ).with_for_update().all()
    return modele.query.populate_existing().filter_by(id=id_ligne).with_for_update().first_or_404()


# ── Pendule ───────────────────────────────────────────────────────────────────
#
# Le serveur fait foi. Rien ne tourne en tâche de fond : le temps restant se déduit du dernier
# appui (top_ms), et la chute du drapeau est constatée par verifier_temps(), appelée à chaque
# action, à l'ouverture du lobby, et par les navigateurs qui voient la pendule arriver à zéro.

CADENCES = ("1+0", "3+2", "5+0", "10+0", "15+10", "30+0")  # minutes + incrément en secondes
DELAI_PREMIER_COUP_MS = 60_000
STATUTS_EN_COURS = ("en_cours", "echec")


def _maintenant_ms() -> int:
    return int(time.time() * 1000)


def _lire_cadence(cadence: str) -> tuple[int, int]:
    """ "3+2" → (180000, 2000) : temps initial et incrément en ms."""
    minutes, increment = cadence.split("+")
    return int(minutes) * 60_000, int(increment) * 1000


def _trait(partie: EchecsPartie) -> str:
    return "blanc" if partie.fen.split()[1] == "w" else "noir"


def _premiers_coups_joues(partie: EchecsPartie) -> bool:
    """La pendule ne démarre qu'une fois que chacun a joué son premier coup."""
    return len(partie.historique_coups or []) >= 2


def _temps_restants(partie: EchecsPartie) -> dict:
    temps = {"blanc": partie.temps_blanc_ms, "noir": partie.temps_noir_ms}
    if partie.top_ms and _premiers_coups_joues(partie):
        trait = _trait(partie)
        temps[trait] = max(0, temps[trait] - (_maintenant_ms() - partie.top_ms))
    return temps


def _delai_premier_coup(partie: EchecsPartie) -> int | None:
    """Temps restant (ms) pour jouer son premier coup, None si la question ne se pose plus."""
    if not partie.top_ms or _premiers_coups_joues(partie):
        return None
    return max(0, DELAI_PREMIER_COUP_MS - (_maintenant_ms() - partie.top_ms))


def _horloge(partie: EchecsPartie) -> dict | None:
    if not partie.cadence:
        return None
    temps = _temps_restants(partie)
    premier_coup = _delai_premier_coup(partie)
    return {
        "blanc_ms": temps["blanc"],
        "noir_ms": temps["noir"],
        "en_marche": _trait(partie) if partie.top_ms and premier_coup is None else None,
        "premier_coup_ms": premier_coup,
    }


def _appuyer_pendule(partie: EchecsPartie):
    """Décompte le temps du joueur au trait et lui ajoute l'incrément. À appeler avant d'enregistrer son coup."""
    if not partie.cadence:
        return
    if _premiers_coups_joues(partie):
        temps = _temps_restants(partie)
        temps[_trait(partie)] += _lire_cadence(partie.cadence)[1]
        partie.temps_blanc_ms, partie.temps_noir_ms = temps["blanc"], temps["noir"]
    partie.top_ms = _maintenant_ms()


def _arreter_pendule(partie: EchecsPartie):
    """Fige les temps restants en fin de partie."""
    if partie.cadence:
        temps = _temps_restants(partie)
        partie.temps_blanc_ms, partie.temps_noir_ms = temps["blanc"], temps["noir"]
        partie.top_ms = None


def _temps_ecoule(partie: EchecsPartie) -> bool:
    if partie.statut not in STATUTS_EN_COURS or not partie.top_ms:
        return False
    premier_coup = _delai_premier_coup(partie)
    if premier_coup is not None:
        return premier_coup == 0
    return _temps_restants(partie)[_trait(partie)] == 0


def verifier_temps(partie: EchecsPartie, sio=None) -> bool:
    """Termine la partie si le temps du joueur au trait est écoulé. Renvoie True si la partie est finie."""
    if _temps_ecoule(partie):
        partie = _verrouiller(EchecsPartie, partie.id)
        # À revérifier : un coup a pu être enregistré avant l'obtention du verrou
        if _temps_ecoule(partie):
            _conclure_au_temps(partie, sio)
        else:
            db.session.commit()  # libère le verrou
    return partie.statut not in STATUTS_EN_COURS


def _conclure_au_temps(partie: EchecsPartie, sio=None):
    if not _premiers_coups_joues(partie):
        partie.statut = "annulee"  # personne ne perd d'ELO si l'adversaire n'était pas là
    else:
        perdant = _trait(partie)
        adversaire = "noir" if perdant == "blanc" else "blanc"
        if chess.Board(partie.fen).has_insufficient_material(adversaire == "blanc"):
            partie.statut = "pat"  # l'adversaire n'a plus de quoi mater : nulle
        else:
            partie.statut = "mat"
            partie.gagnant = adversaire
    partie.raison_fin = "temps"
    partie.nulle_proposee_par = None
    _arreter_pendule(partie)
    db.session.commit()
    mettre_a_jour_elo(partie, sio)
    _emettre_etat(sio, partie.id)


# ── ELO ───────────────────────────────────────────────────────────────────────


def get_ou_creer_elo(utilisateur_id: int) -> EchecsElo:
    elo = EchecsElo.query.filter_by(utilisateur_id=utilisateur_id).first()
    if not elo:
        elo = EchecsElo(utilisateur_id=utilisateur_id, rating=1500, rd=350, volatilite=0.06)
        db.session.add(elo)
        db.session.flush()
    return elo


# Constantes Glicko-2
TAU = 0.5  # contrainte sur la volatilité (0.3-1.2, 0.5 recommandé)
EPSILON = 0.000001
PERIODE_RATING = timedelta(days=7)  # 1 période = 7 jours
RD_MAX = 350.0


# Augmentation automatique de RD pendant une période d'inactivité
def _aware(dt):
    """Rattache UTC à une date naïve relue depuis la base."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def appliquer_inactivite_rd():
    """
    Augmente le RD des joueurs inactifs : φ' = √(φ² + n·σ²),
    n = nombre de périodes entières écoulées depuis mis_a_jour_le.
    Idempotent : mis_a_jour_le avance de n périodes exactement.
    """
    maintenant = datetime.now(timezone.utc)

    for elo in EchecsElo.query.filter(EchecsElo.rd < RD_MAX).all():
        ref = _aware(elo.mis_a_jour_le)
        if ref is None:
            continue

        n = int((maintenant - ref) / PERIODE_RATING)
        if n < 1:
            continue

        phi = elo.rd / 173.7178
        phi_new = math.sqrt(phi**2 + n * elo.volatilite**2)
        elo.rd = min(RD_MAX, phi_new * 173.7178)
        elo.mis_a_jour_le = ref + n * PERIODE_RATING  # explicite : évite la dérive

    db.session.commit()


# Mis à jour en fin de partie
def _g(rd):
    return 1 / math.sqrt(1 + 3 * rd**2 / math.pi**2)


def _E(r, ri, rdi):
    return 1 / (1 + math.exp(-_g(rdi) * (r - ri)))


def glicko2_update(r, rd, sigma, opponents):
    """
    Met à jour le rating Glicko-2 d'un joueur.

    r, rd, sigma : rating, RD et volatilité du joueur (échelle Glicko-2)
    opponents    : liste de tuples (ri, rdi, score)
                   ri, rdi = rating et RD de l'adversaire (échelle Glicko-2)
                   score   = 1.0 victoire, 0.5 nulle, 0.0 défaite

    Retourne (r_new, rd_new, sigma_new) en échelle Glicko-2
    """
    if not opponents:
        # Pas de partie : RD augmente (inactivité)
        rd_new = min(math.sqrt(rd**2 + sigma**2), 350 / 173.7178)
        return r, rd_new, sigma

    # Étape 3 : calculer v (variance estimée)
    v = 0
    for ri, rdi, _ in opponents:
        g_rdi = _g(rdi)
        E_val = _E(r, ri, rdi)
        v += g_rdi**2 * E_val * (1 - E_val)
    v = 1 / v

    # Étape 4 : calculer delta
    delta = 0
    for ri, rdi, s in opponents:
        g_rdi = _g(rdi)
        E_val = _E(r, ri, rdi)
        delta += g_rdi * (s - E_val)
    delta *= v

    # Étape 5 : nouvelle volatilité via algorithme Illinois
    a = math.log(sigma**2)
    phi = rd

    def f(x):
        ex = math.exp(x)
        d2 = phi**2 + v + ex
        return ex * (delta**2 - phi**2 - v - ex) / (2 * d2**2) - (x - a) / TAU**2

    A = a
    fA = f(A)
    if delta**2 > phi**2 + v:
        B = math.log(delta**2 - phi**2 - v)
    else:
        k = 1
        while f(a - k * TAU) < 0:
            k += 1
        B = a - k * TAU
    fB = f(B)

    max_iter = 100
    i = 0
    while abs(B - A) > EPSILON and i < max_iter:
        C = A + (A - B) * fA / (fB - fA)
        fC = f(C)
        if fC * fB < 0:
            A, fA = B, fB
        else:
            fA = fA / 2
        B, fB = C, fC
        i += 1

    sigma_new = math.exp(A / 2)

    # Étape 6 : nouveau RD
    phi_star = math.sqrt(rd**2 + sigma_new**2)

    # Étape 7 : nouveau rating et RD
    rd_new = 1 / math.sqrt(1 / phi_star**2 + 1 / v)
    r_new = r + rd_new**2 * sum(_g(rdi) * (s - _E(r, ri, rdi)) for ri, rdi, s in opponents)

    return r_new, rd_new, sigma_new


def _to_glicko2(r, rd):
    """Convertit rating/RD de l'échelle classique (1500 base) vers Glicko-2."""
    return (r - 1500) / 173.7178, rd / 173.7178


def _from_glicko2(r, rd):
    """Convertit rating/RD de l'échelle Glicko-2 vers l'échelle classique."""
    return round(173.7178 * r + 1500), 173.7178 * rd


def _rating_ia_effectif(rating_humain: int) -> int:
    return max(1320, min(rating_humain + 10, 3190))


def mettre_a_jour_elo(partie: EchecsPartie, sio=None):
    if partie.elo_calcule or partie.statut not in ("mat", "pat"):
        return

    variations = {}

    if partie.mode == "ia":
        id_humain = _id_humain(partie)
        elo_humain = get_ou_creer_elo(id_humain)
        ancien_r = elo_humain.rating
        ancien_rd = elo_humain.rd

        couleur_humain = "blanc" if partie.blanc_id == id_humain else "noir"
        if partie.gagnant == couleur_humain:
            score = 1.0
        elif partie.statut == "pat":
            score = 0.5
        else:
            score = 0.0

        # L'IA a un RD fixe de 100 (rating assez certain), rating = celui réellement joué par Stockfish
        rating_ia = _rating_ia_effectif(elo_humain.rating)
        r_h, rd_h = _to_glicko2(elo_humain.rating, elo_humain.rd)
        r_ia, rd_ia = _to_glicko2(rating_ia, 100)

        r_new, rd_new, sigma_new = glicko2_update(r_h, rd_h, elo_humain.volatilite, [(r_ia, rd_ia, score)])
        nouveau_r, nouveau_rd = _from_glicko2(r_new, rd_new)
        nouveau_r = max(100, nouveau_r)

        elo_humain.rating = nouveau_r
        elo_humain.rd = max(30, nouveau_rd)
        elo_humain.volatilite = sigma_new
        elo_humain.nb_parties += 1
        elo_humain.derniere_partie = datetime.now(timezone.utc)
        if elo_humain.parties_retour > 0:
            elo_humain.parties_retour -= 1
        if score == 1.0:
            elo_humain.victoires += 1
        elif score == 0.5:
            elo_humain.nulles += 1
        else:
            elo_humain.defaites += 1

        variations[str(id_humain)] = {"avant": ancien_r, "apres": nouveau_r, "rd": round(elo_humain.rd)}
        variations["ia"] = {"avant": rating_ia, "apres": rating_ia}

    else:
        elo_blanc = get_ou_creer_elo(partie.blanc_id)
        elo_noir = get_ou_creer_elo(partie.noir_id)
        ancien_rb, ancien_rdb = elo_blanc.rating, elo_blanc.rd
        ancien_rn, ancien_rdn = elo_noir.rating, elo_noir.rd

        if partie.gagnant == "blanc":
            sb, sn = 1.0, 0.0
        elif partie.gagnant == "noir":
            sb, sn = 0.0, 1.0
        else:
            sb, sn = 0.5, 0.5

        r_b, rd_b = _to_glicko2(elo_blanc.rating, elo_blanc.rd)
        r_n, rd_n = _to_glicko2(elo_noir.rating, elo_noir.rd)

        r_b_new, rd_b_new, sigma_b_new = glicko2_update(r_b, rd_b, elo_blanc.volatilite, [(r_n, rd_n, sb)])
        r_n_new, rd_n_new, sigma_n_new = glicko2_update(r_n, rd_n, elo_noir.volatilite, [(r_b, rd_b, sn)])

        nouveau_rb, nouveau_rdb = _from_glicko2(r_b_new, rd_b_new)
        nouveau_rn, nouveau_rdn = _from_glicko2(r_n_new, rd_n_new)
        nouveau_rb = max(100, nouveau_rb)
        nouveau_rn = max(100, nouveau_rn)

        elo_blanc.rating = nouveau_rb
        elo_blanc.rd = max(30, nouveau_rdb)
        elo_blanc.volatilite = sigma_b_new
        elo_noir.rating = nouveau_rn
        elo_noir.rd = max(30, nouveau_rdn)
        elo_noir.volatilite = sigma_n_new

        for elo, score in [(elo_blanc, sb), (elo_noir, sn)]:
            elo.nb_parties += 1
            elo.derniere_partie = datetime.now(timezone.utc)
            if elo.parties_retour > 0:
                elo.parties_retour -= 1
            if score == 1.0:
                elo.victoires += 1
            elif score == 0.5:
                elo.nulles += 1
            else:
                elo.defaites += 1

        variations[str(partie.blanc_id)] = {"avant": ancien_rb, "apres": nouveau_rb, "rd": round(elo_blanc.rd)}
        variations[str(partie.noir_id)] = {"avant": ancien_rn, "apres": nouveau_rn, "rd": round(elo_noir.rd)}

    partie.elo_calcule = True
    partie.elo_variation = variations
    db.session.commit()
    _emettre_lobby(sio)


RD_SEUIL_CLASSEMENT = 150  # RD en dessous duquel un rating est jugé assez fiable pour être classé


def leaderboard_elo(utilisateur_id: int) -> dict:
    classement_fiable = EchecsElo.query.filter(EchecsElo.rd <= RD_SEUIL_CLASSEMENT)

    top10 = classement_fiable.order_by(EchecsElo.rating.desc()).limit(10).all()
    top10_ids = {e.utilisateur_id for e in top10}
    nb_classes = classement_fiable.count()

    mon_elo = EchecsElo.query.filter_by(utilisateur_id=utilisateur_id).first()

    eligible = bool(mon_elo) and mon_elo.rd <= RD_SEUIL_CLASSEMENT
    dans_top10 = utilisateur_id in top10_ids
    ma_position = None
    mon_percentile = None

    if eligible:
        ma_position = (
            EchecsElo.query.filter(
                EchecsElo.rd <= RD_SEUIL_CLASSEMENT,
                EchecsElo.rating > mon_elo.rating,
            ).count()
            + 1
        )
        if nb_classes:
            mon_percentile = max(1, math.ceil(100 * ma_position / nb_classes))

    return {
        "top10": [e.to_dict() for e in top10],
        "mon_elo": mon_elo.to_dict() if mon_elo else None,
        "ma_position": ma_position,
        "mon_percentile": mon_percentile,
        "eligible": eligible,
        "dans_top10": dans_top10,
        "nb_classes": nb_classes,
    }


def _rd_apres_partie(partie: EchecsPartie, utilisateur_id: int, resultat: str, rd: float, volatilite: float):
    """
    RD et volatilité d'un joueur après une partie, connaissant ceux d'avant.
    Les anciennes parties n'ont pas enregistré le RD : on refait alors le calcul de Glicko-2,
    en supposant l'adversaire humain tout juste classé et sans compter l'inactivité.
    """
    variations = partie.elo_variation
    moi = variations[str(utilisateur_id)]
    # Absent des plus vieilles parties : on le suppose alors de même niveau
    adversaire = next((v for cle, v in variations.items() if cle != str(utilisateur_id)), moi)
    rd_adversaire = 100 if partie.mode == "ia" else adversaire.get("rd", RD_SEUIL_CLASSEMENT)
    score = {"victoire": 1.0, "nulle": 0.5, "defaite": 0.0}[resultat]
    r, phi, volatilite = glicko2_update(
        *_to_glicko2(moi["avant"], rd), volatilite, [(*_to_glicko2(adversaire["avant"], rd_adversaire), score)]
    )
    return moi.get("rd", max(30, _from_glicko2(r, phi)[1])), volatilite


def stats_joueur(utilisateur_id: int) -> dict:
    """
    Bilan et historique ELO d'un joueur, reconstruits à partir de ses parties classées,
    y compris celles jouées avant l'ajout de cette page.
    L'historique ne commence que lorsque l'ELO devient assez fiable pour le classement :
    avant, il fait de grands bonds qui ne disent rien du niveau.
    """
    from app.models import Utilisateur

    utilisateur = Utilisateur.query.get_or_404(utilisateur_id)
    elo = EchecsElo.query.filter_by(utilisateur_id=utilisateur_id).first()
    parties = (
        EchecsPartie.query.filter(
            EchecsPartie.elo_calcule.is_(True),
            db.or_(EchecsPartie.blanc_id == utilisateur_id, EchecsPartie.noir_id == utilisateur_id),
        )
        .order_by(EchecsPartie.modifie_le, EchecsPartie.id)
        .all()
    )

    categories = ("total", "blanc", "noir", "humain", "ia")
    bilan = {c: {"victoire": 0, "nulle": 0, "defaite": 0} for c in categories}
    historique = []
    rd, volatilite = RD_MAX, 0.06
    for p in parties:
        couleur = "blanc" if p.blanc_id == utilisateur_id else "noir"
        resultat = "nulle" if p.gagnant is None else "victoire" if p.gagnant == couleur else "defaite"
        for categorie in ("total", couleur, p.mode):
            bilan[categorie][resultat] += 1

        variation = (p.elo_variation or {}).get(str(utilisateur_id))
        if not variation:
            continue
        rd, volatilite = _rd_apres_partie(p, utilisateur_id, resultat, rd, volatilite)
        if historique or rd <= RD_SEUIL_CLASSEMENT:
            historique.append({"date": p.modifie_le.isoformat() + "Z", "elo": variation["apres"]})

    return {
        "joueur": {"id": utilisateur.id, "prenom": utilisateur.prenom, "nom": utilisateur.nom},
        "elo": elo.rating if elo else None,
        "elo_max": max((h["elo"] for h in historique), default=None),
        "bilan": bilan,
        "historique": historique,
    }


# ── Helpers internes ──────────────────────────────────────────────────────────


def _id_humain(partie: EchecsPartie) -> int:
    """Retourne l'id du joueur humain (l'autre est l'IA)."""
    return partie.blanc_id if partie.blanc_id else partie.noir_id


def _spawn_stockfish(app, partie_id: int, fen: str, rating_ia: int, sio=None):
    """Lance Stockfish en arrière-plan via gevent."""

    def bg():
        with app.app_context():
            coup_ia = _stockfish(fen, elo_cible=rating_ia)
            p = EchecsPartie.query.get(partie_id)
            if p and p.statut in STATUTS_EN_COURS:
                b = chess.Board(p.fen)
                b.push(coup_ia)
                _sauvegarder(p, b, coup_ia)
                if p.statut in ("mat", "pat"):
                    mettre_a_jour_elo(p, sio)
                _emettre_etat(sio, partie_id)

    gevent.spawn(bg)


# ── Conversion plateau ────────────────────────────────────────────────────────


def fen_vers_plateau(fen: str) -> dict:
    board = chess.Board(fen)
    noms = {
        chess.PAWN: "p",
        chess.KNIGHT: "n",
        chess.BISHOP: "b",
        chess.ROOK: "r",
        chess.QUEEN: "q",
        chess.KING: "k",
    }
    result = {}
    for sq, piece in board.piece_map().items():
        col = chess.square_file(sq)
        row = 7 - chess.square_rank(sq)
        idx = row * 8 + col
        sym = noms[piece.piece_type]
        result[str(idx)] = {
            "piece": sym.upper() if piece.color == chess.WHITE else sym,
            "couleur": "blanc" if piece.color == chess.WHITE else "noir",
        }
    return result


VALEURS_PIECES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}


def bilan_materiel(partie: EchecsPartie) -> dict:
    """
    Pièces prises par chaque camp et avantage matériel (positif si les blancs sont devant).
    Les prises viennent de l'historique et non du plateau, pour ne pas compter
    un pion promu comme un pion pris. L'avantage, lui, se lit sur le plateau.
    """
    prises = {chess.WHITE: [], chess.BLACK: []}
    board = chess.Board()
    for uci in partie.historique_coups or []:
        coup = chess.Move.from_uci(uci)
        if board.is_en_passant(coup):
            prises[board.turn].append(chess.PAWN)
        elif board.is_capture(coup):
            prises[board.turn].append(board.piece_type_at(coup.to_square))
        board.push(coup)

    avantage = sum(
        VALEURS_PIECES.get(p.piece_type, 0) * (1 if p.color == chess.WHITE else -1)
        for p in chess.Board(partie.fen).piece_map().values()
    )

    # Symboles comme dans le plateau : majuscule pour une pièce blanche. Triés par valeur décroissante.
    return {
        "prises_blanc": [chess.piece_symbol(t) for t in sorted(prises[chess.WHITE], reverse=True)],
        "prises_noir": [chess.piece_symbol(t).upper() for t in sorted(prises[chess.BLACK], reverse=True)],
        "avantage": avantage,
    }


def statut_partie(board: chess.Board) -> str:
    if board.is_checkmate():
        return "mat"
    if board.is_check():
        return "echec"
    if (
        board.is_stalemate()
        or board.is_insufficient_material()
        or board.is_seventyfive_moves()
        or board.is_fivefold_repetition()
    ):
        return "pat"
    return "en_cours"  # J'appelle PAT les nulles en général


def idx_vers_sq(idx: int) -> chess.Square:
    return chess.square(idx % 8, 7 - idx // 8)


def sq_vers_idx(sq: chess.Square) -> int:
    return (7 - chess.square_rank(sq)) * 8 + chess.square_file(sq)


# ── Défis ─────────────────────────────────────────────────────────────────────


def parties_en_cours(utilisateur_id: int) -> list[EchecsPartie]:
    """Parties non terminées d'un joueur, la plus récemment jouée en premier."""
    return (
        EchecsPartie.query.filter(
            EchecsPartie.statut.in_(STATUTS_EN_COURS),
            db.or_(EchecsPartie.blanc_id == utilisateur_id, EchecsPartie.noir_id == utilisateur_id),
        )
        .order_by(EchecsPartie.modifie_le.desc())
        .all()
    )


def _id_adversaire(partie: EchecsPartie, utilisateur_id: int) -> int | None:
    """Id de l'adversaire, None s'il s'agit de l'IA."""
    return partie.noir_id if partie.blanc_id == utilisateur_id else partie.blanc_id


def _verifier_adversaire_libre(utilisateur_id: int, adversaire_id: int | None):
    """Refuse une nouvelle partie sans pendule s'il en reste une contre le même adversaire (None pour l'IA)."""
    if any(
        not p.cadence and _id_adversaire(p, utilisateur_id) == adversaire_id for p in parties_en_cours(utilisateur_id)
    ):
        qui = "l'IA" if adversaire_id is None else "cet adversaire"
        raise ValueError(f"Tu as déjà une partie en cours contre {qui}")


def _joue_a_la_pendule(utilisateur_id: int) -> bool:
    """Une seule partie à la pendule à la fois : on ne peut pas être devant deux échiquiers."""
    return any(p.cadence and not verifier_temps(p) for p in parties_en_cours(utilisateur_id))


def _resume_partie(partie: EchecsPartie, utilisateur_id: int) -> dict:
    ma_couleur = "blanc" if partie.blanc_id == utilisateur_id else "noir"
    adversaire = partie.noir if ma_couleur == "blanc" else partie.blanc
    trait = "blanc" if chess.Board(partie.fen).turn == chess.WHITE else "noir"
    return {
        "id": partie.id,
        "mode": partie.mode,
        "cadence": partie.cadence,
        "adversaire_pseudo": adversaire.nom_utilisateur if adversaire else "Stockfish",
        "ma_couleur": ma_couleur,
        "mon_tour": trait == ma_couleur,
        "modifie_le": partie.modifie_le.isoformat() + "Z",
    }


def liste_defis(utilisateur_id: int) -> dict:
    expiry = datetime.now(timezone.utc) - EXPIRY_DEFIS

    ouverts = (
        EchecsDefi.query.filter(
            EchecsDefi.statut == "en_attente",
            EchecsDefi.mode == "humain",
            EchecsDefi.adversaire_id == None,
            EchecsDefi.createur_id != utilisateur_id,
            EchecsDefi.cree_le > expiry,
        )
        .order_by(EchecsDefi.cree_le.desc())
        .all()
    )

    recus = EchecsDefi.query.filter(
        EchecsDefi.statut == "en_attente",
        EchecsDefi.mode == "humain",
        EchecsDefi.adversaire_id == utilisateur_id,
        EchecsDefi.cree_le > expiry,
    ).all()

    mon_defi = EchecsDefi.query.filter_by(createur_id=utilisateur_id, statut="en_attente").first()

    parties = [p for p in parties_en_cours(utilisateur_id) if not verifier_temps(p)]
    parties.sort(key=lambda p: p.cadence is None)  # celles à la pendule d'abord, tri stable
    adversaires_occupes = {_id_adversaire(p, utilisateur_id) for p in parties if not p.cadence}
    a_la_pendule = any(p.cadence for p in parties)

    def fmt(d):
        return {
            "id": d.id,
            "createur_id": d.createur_id,
            "createur_pseudo": d.createur.nom_utilisateur,
            "adversaire_id": d.adversaire_id,
            "cree_le": d.cree_le.isoformat() + "Z",
            "cadence": d.cadence,
            # Une seule partie sans pendule par adversaire, une seule partie à la pendule en tout
            "bloque": a_la_pendule if d.cadence else d.createur_id in adversaires_occupes,
        }

    return {
        "ouverts": [fmt(d) for d in ouverts],
        "recus": [fmt(d) for d in recus],
        "le_mien": fmt(mon_defi) if mon_defi else None,
        "parties": [_resume_partie(p, utilisateur_id) for p in parties],
    }


def creer_defi(utilisateur, data: dict, sio=None) -> dict:
    from flask import current_app

    mode = data.get("mode", "humain")
    if mode == "ia":
        _verifier_adversaire_libre(utilisateur.id, None)

    EchecsDefi.query.filter_by(createur_id=utilisateur.id, statut="en_attente").update({"statut": "annule"})

    if mode == "ia":
        # Vérifier que Stockfish est disponible avant de créer la partie
        if not shutil.which(STOCKFISH_PATH):
            raise ValueError("Stockfish introuvable. Le mode IA est indisponible.")
        niveau = max(1, min(int(data.get("niveau_ia", 10)), 20))
        defi = EchecsDefi(createur_id=utilisateur.id, mode="ia", statut="accepte")
        db.session.add(defi)
        db.session.flush()

        if random.random() < 0.5:
            blanc_id_ia, noir_id_ia = utilisateur.id, None  # joueur blanc, IA noire
        else:
            blanc_id_ia, noir_id_ia = None, utilisateur.id  # IA blanche, joueur noir

        partie = EchecsPartie(
            defi_id=defi.id,
            mode="ia",
            niveau_ia=niveau,
            blanc_id=blanc_id_ia,
            noir_id=noir_id_ia,
        )
        db.session.add(partie)
        db.session.commit()

        # Si IA est blanche, elle joue le premier coup
        if blanc_id_ia is None:
            elo_h = EchecsElo.query.filter_by(utilisateur_id=utilisateur.id).first()
            rating_ia = _rating_ia_effectif(elo_h.rating if elo_h else 1500)
            app = current_app._get_current_object()
            _spawn_stockfish(app, partie.id, partie.fen, rating_ia, sio)

        return {"partie_id": partie.id, "mode": "ia"}

    cadence = data.get("cadence") or None
    if cadence and cadence not in CADENCES:
        raise ValueError("Cadence inconnue")
    if cadence and _joue_a_la_pendule(utilisateur.id):
        raise ValueError("Termine d'abord ta partie à la pendule")

    adversaire_id = None
    if data.get("pseudo_adversaire"):
        from app.models import Utilisateur

        cible = Utilisateur.query.filter_by(nom_utilisateur=data["pseudo_adversaire"]).first()
        if not cible:
            raise ValueError("Utilisateur introuvable")
        if cible.id == utilisateur.id:
            raise ValueError("Tu ne peux pas te défier toi-même")
        if not cadence:
            _verifier_adversaire_libre(utilisateur.id, cible.id)
        adversaire_id = cible.id

    defi = EchecsDefi(createur_id=utilisateur.id, adversaire_id=adversaire_id, mode="humain", cadence=cadence)
    db.session.add(defi)
    db.session.commit()
    _emettre_lobby(sio)
    return {"defi_id": defi.id, "mode": "humain"}


def annuler_defi(defi_id: int, utilisateur_id: int, sio=None):
    defi = EchecsDefi.query.get_or_404(defi_id)
    if defi.createur_id != utilisateur_id:
        raise PermissionError("Pas ton défi")
    defi.statut = "annule"
    db.session.commit()
    _emettre_lobby(sio)


def accepter_defi(defi_id: int, utilisateur, sio=None) -> dict:
    utilisateur_id = utilisateur.id
    createur_id = EchecsDefi.query.get_or_404(defi_id).createur_id
    # Clôt les parties tombées au temps. À faire avant le verrou, que cela libérerait
    for joueur_id in (utilisateur_id, createur_id):
        _joue_a_la_pendule(joueur_id)

    # Ni deux acceptations du même défi, ni deux parties lancées en même temps pour un même joueur
    defi = _verrouiller(EchecsDefi, defi_id, joueurs=(utilisateur_id, createur_id))
    if defi.statut != "en_attente":
        raise ValueError("Défi plus disponible")
    if defi.createur_id == utilisateur_id:
        raise ValueError("Tu ne peux pas accepter ton propre défi")
    if defi.adversaire_id and defi.adversaire_id != utilisateur_id:
        raise PermissionError("Ce défi ne t'est pas destiné")
    if not defi.cadence:
        _verifier_adversaire_libre(utilisateur_id, defi.createur_id)
    elif any(p.cadence for p in parties_en_cours(utilisateur_id)):
        raise ValueError("Termine d'abord ta partie à la pendule")
    elif any(p.cadence for p in parties_en_cours(createur_id)):
        raise ValueError("Ton adversaire joue déjà une partie à la pendule")

    joueurs = [defi.createur_id, utilisateur_id]
    random.shuffle(joueurs)
    blanc_id, noir_id = joueurs

    partie = EchecsPartie(
        defi_id=defi.id,
        mode="humain",
        blanc_id=blanc_id,
        noir_id=noir_id,
        cadence=defi.cadence,
    )
    if defi.cadence:
        partie.temps_blanc_ms = partie.temps_noir_ms = _lire_cadence(defi.cadence)[0]
        partie.top_ms = _maintenant_ms()
    defi.statut = "accepte"
    db.session.add(partie)
    db.session.commit()
    _emettre_lobby(sio)
    if sio:
        sio.emit("echecs_defi_accepte", {"partie_id": partie.id}, room=ROOM_JOUEUR(defi.createur_id))
    return {"partie_id": partie.id}


# ── Partie ────────────────────────────────────────────────────────────────────


def get_partie(partie_id: int) -> dict:
    partie = EchecsPartie.query.get_or_404(partie_id)
    board = chess.Board(partie.fen)
    d = partie.to_dict()
    d["plateau"] = fen_vers_plateau(partie.fen)
    d["trait"] = "blanc" if board.turn == chess.WHITE else "noir"
    d["elo_variation"] = partie.elo_variation
    d["materiel"] = bilan_materiel(partie)
    d["horloge"] = _horloge(partie)

    if partie.mode == "ia":
        hum_id = _id_humain(partie)
        elo_h = EchecsElo.query.filter_by(utilisateur_id=hum_id).first()
        rating_h = elo_h.rating if elo_h else 1500
        rating_ia = _rating_ia_effectif(rating_h)
        if partie.blanc_id == hum_id:
            d["elo_blanc"] = rating_h
            d["elo_noir"] = rating_ia
        else:
            d["elo_blanc"] = rating_ia
            d["elo_noir"] = rating_h
    else:
        elo_b = EchecsElo.query.filter_by(utilisateur_id=partie.blanc_id).first() if partie.blanc_id else None
        elo_n = EchecsElo.query.filter_by(utilisateur_id=partie.noir_id).first() if partie.noir_id else None
        d["elo_blanc"] = elo_b.rating if elo_b else 1500
        d["elo_noir"] = elo_n.rating if elo_n else 1500

    return d


def signaler_temps_ecoule(partie_id: int, sio=None) -> dict:
    """Un navigateur voit une pendule à zéro : on vérifie, et on lui renvoie l'état qui fait foi."""
    verifier_temps(EchecsPartie.query.get_or_404(partie_id), sio)
    return get_partie(partie_id)


def coups_legaux(partie_id: int, case_idx: int, utilisateur_id: int) -> list:
    partie = EchecsPartie.query.get_or_404(partie_id)
    board = chess.Board(partie.fen)

    est_blanc = partie.blanc_id == utilisateur_id
    est_noir = partie.noir_id == utilisateur_id

    if not (est_blanc or est_noir):
        return []
    if board.turn == chess.WHITE and not est_blanc:
        return []
    if board.turn == chess.BLACK and not est_noir:
        return []

    from_sq = idx_vers_sq(case_idx)
    return [sq_vers_idx(m.to_square) for m in board.legal_moves if m.from_square == from_sq]


def jouer_coup(partie_id: int, utilisateur_id: int, data: dict, sio=None) -> dict:
    from flask import current_app

    partie = _verrouiller(EchecsPartie, partie_id)
    board = chess.Board(partie.fen)

    if partie.statut not in STATUTS_EN_COURS:
        raise ValueError("Partie terminée")

    est_blanc = partie.blanc_id == utilisateur_id
    est_noir = partie.noir_id == utilisateur_id

    if not (est_blanc or est_noir):
        raise PermissionError("Tu ne participes pas à cette partie")
    if board.turn == chess.WHITE and not est_blanc:
        raise PermissionError("Pas ton tour")
    if board.turn == chess.BLACK and not est_noir:
        raise PermissionError("Pas ton tour")
    if _temps_ecoule(partie):  # coup arrivé trop tard
        _conclure_au_temps(partie, sio)
        return get_partie(partie_id)

    from_sq = idx_vers_sq(data["de"])
    to_sq = idx_vers_sq(data["vers"])

    piece = board.piece_at(from_sq)
    besoin_promo = piece and piece.piece_type == chess.PAWN and chess.square_rank(to_sq) in (0, 7)
    if besoin_promo and not data.get("promotion"):
        return {"besoin_promotion": True, "de": data["de"], "vers": data["vers"]}

    promo_type = None
    if data.get("promotion"):
        promo_type = chess.Piece.from_symbol(data["promotion"].lower()).piece_type

    move = chess.Move(from_sq, to_sq, promotion=promo_type)
    if move not in board.legal_moves:
        raise ValueError("Coup illégal")

    board.push(move)
    _appuyer_pendule(partie)
    # Jouer un coup revient à refuser la nulle proposée par l'adversaire
    if partie.nulle_proposee_par != utilisateur_id:
        partie.nulle_proposee_par = None
    _sauvegarder(partie, board, move)

    if partie.statut in ("mat", "pat"):
        mettre_a_jour_elo(partie, sio)
        etat = get_partie(partie_id)
        _emettre_etat(sio, partie_id)
        return etat

    # Mode IA : Stockfish répond en arrière-plan
    if partie.mode == "ia" and partie.statut in STATUTS_EN_COURS:
        hum_id = _id_humain(partie)
        elo_h = EchecsElo.query.filter_by(utilisateur_id=hum_id).first()
        rating_ia = _rating_ia_effectif(elo_h.rating if elo_h else 1500)
        app = current_app._get_current_object()
        _spawn_stockfish(app, partie.id, partie.fen, rating_ia, sio)

    etat = get_partie(partie_id)
    _emettre_etat(sio, partie_id)
    _signaler_tour(sio, partie, utilisateur_id)
    return etat


def abandonner(partie_id: int, utilisateur_id: int, sio=None) -> dict:
    partie = _verrouiller(EchecsPartie, partie_id)
    if _temps_ecoule(partie):
        _conclure_au_temps(partie, sio)
    if partie.statut not in STATUTS_EN_COURS:
        raise ValueError("Partie déjà terminée")
    est_blanc = partie.blanc_id == utilisateur_id
    est_noir = partie.noir_id == utilisateur_id
    if not (est_blanc or est_noir):
        raise PermissionError("Tu ne participes pas à cette partie")

    partie.statut = "mat"
    partie.gagnant = "noir" if est_blanc else "blanc"
    partie.raison_fin = "abandon"
    _arreter_pendule(partie)
    db.session.commit()
    mettre_a_jour_elo(partie, sio)
    etat = get_partie(partie_id)
    _emettre_etat(sio, partie_id)
    return etat


def proposer_nulle(partie_id: int, utilisateur_id: int, sio=None) -> dict:
    partie = _verrouiller(EchecsPartie, partie_id)
    if _temps_ecoule(partie):
        _conclure_au_temps(partie, sio)
    if partie.statut not in STATUTS_EN_COURS:
        raise ValueError("Partie déjà terminée")
    if partie.mode == "ia":
        raise ValueError("Pas de nulle contre l'IA")
    est_blanc = partie.blanc_id == utilisateur_id
    est_noir = partie.noir_id == utilisateur_id
    if not (est_blanc or est_noir):
        raise PermissionError("Tu ne participes pas à cette partie")

    partie.nulle_proposee_par = utilisateur_id
    db.session.commit()
    _emettre_etat(sio, partie_id)
    return {"ok": True}


def accepter_nulle(partie_id: int, utilisateur_id: int, sio=None) -> dict:
    partie = _verrouiller(EchecsPartie, partie_id)
    if _temps_ecoule(partie):
        _conclure_au_temps(partie, sio)
    if partie.statut not in STATUTS_EN_COURS:
        raise ValueError("Partie déjà terminée")
    if utilisateur_id not in (partie.blanc_id, partie.noir_id):
        raise PermissionError("Tu ne participes pas à cette partie")
    if partie.nulle_proposee_par is None:
        raise ValueError("Aucune proposition de nulle")
    if partie.nulle_proposee_par == utilisateur_id:
        raise ValueError("Tu ne peux pas accepter ta propre proposition")

    partie.statut = "pat"
    partie.gagnant = None
    partie.nulle_proposee_par = None
    partie.raison_fin = "accord"
    _arreter_pendule(partie)
    db.session.commit()
    mettre_a_jour_elo(partie, sio)
    etat = get_partie(partie_id)
    _emettre_etat(sio, partie_id)
    return etat


# ── Helpers bas niveau ────────────────────────────────────────────────────────


def statut_partie_avec_historique(partie) -> str:
    board = chess.Board()
    for uci in partie.historique_coups or []:
        try:
            board.push(chess.Move.from_uci(uci))
        except Exception:
            break
    if board.is_checkmate():
        return "mat"
    if board.is_check():
        return "echec"
    if board.is_stalemate():
        return "pat"
    if board.is_insufficient_material():
        return "pat"
    if board.is_seventyfive_moves():
        return "pat"
    if board.is_fivefold_repetition():
        return "pat"
    # Répétition threefold (proposable) — on la détecte comme pat automatique
    if board.is_repetition(3):
        return "pat"
    return "en_cours"


def _sauvegarder(partie, board, move):
    partie.fen = board.fen()
    partie.dernier_coup = move.uci()
    # Historique pour détecter les répétitions
    historique = list(partie.historique_coups or [])
    historique.append(move.uci())
    partie.historique_coups = historique
    partie.statut = statut_partie_avec_historique(partie)
    partie.gagnant = None
    if partie.statut == "mat":
        partie.gagnant = "noir" if board.turn == chess.WHITE else "blanc"
    if partie.statut not in STATUTS_EN_COURS:
        partie.top_ms = None  # le temps du dernier coup a déjà été décompté
    db.session.commit()


TIMEOUT_SECONDES = 10
PERTE_MAX_CP = 300


def _coup_secours(fen: str) -> chess.Move:
    """Coup de repli rapide si Stockfish met trop de temps."""
    sf = Stockfish(path=STOCKFISH_PATH)
    sf.set_fen_position(fen)
    sf.set_depth(8)
    bestmove = sf.get_best_move()
    if bestmove is None:
        board = chess.Board(fen)
        return next(iter(board.legal_moves))
    return chess.Move.from_uci(bestmove)


def _stockfish_logique(fen: str, elo_cible: int) -> chess.Move:
    board_tmp = chess.Board(fen)
    nb_pieces = len(board_tmp.piece_map())
    en_finale = nb_pieces <= 7

    sf = Stockfish(path=STOCKFISH_PATH)
    sf.set_fen_position(fen)

    if en_finale:
        sf.update_engine_parameters({"UCI_LimitStrength": False})
        sf.set_depth(15)
        bestmove = sf.get_best_move()
        if bestmove is None:
            raise ValueError("Stockfish n'a pas retourné de coup")
        return chess.Move.from_uci(bestmove)

    # 0. Juste l'éval de référence (pas besoin du coup pour l'instant)
    sf.update_engine_parameters({"UCI_LimitStrength": False})
    sf.set_depth(8)
    eval_actuelle = sf.get_evaluation()

    # Mat forcé -> seul cas où on a besoin du coup dès maintenant
    if eval_actuelle["type"] == "mate" and eval_actuelle["value"] > 0:
        bestmove = sf.get_best_move()
        if bestmove is not None:
            return chess.Move.from_uci(bestmove)

    eval_objectif_cp = eval_actuelle["value"] if eval_actuelle["type"] == "cp" else None

    # 1. Coup "humain" (moteur bridé)
    sf.update_engine_parameters({"UCI_LimitStrength": True, "UCI_Elo": elo_cible})
    coup_humain = sf.get_best_move()
    if coup_humain is None:
        sf.update_engine_parameters({"UCI_LimitStrength": False})
        bestmove = sf.get_best_move()
        if bestmove is None:
            raise ValueError("Stockfish n'a pas retourné de coup")
        return chess.Move.from_uci(bestmove)

    if eval_objectif_cp is None:
        return chess.Move.from_uci(coup_humain)

    # 2. Éval après le coup humain (une seule recherche)
    board_test = chess.Board(fen)
    board_test.push(chess.Move.from_uci(coup_humain))
    sf.update_engine_parameters({"UCI_LimitStrength": False})
    sf.set_fen_position(board_test.fen())
    eval_apres = sf.get_evaluation()

    if eval_apres["type"] == "mate":
        perte = 100000 if eval_apres["value"] < 0 else -100000
    else:
        perte = eval_objectif_cp - (-eval_apres["value"])

    # 3. On ne cherche le vrai meilleur coup QUE si le coup humain est catastrophique
    if perte > PERTE_MAX_CP:
        sf.set_fen_position(fen)
        coup_objectif = sf.get_best_move()
        if coup_objectif is not None:
            return chess.Move.from_uci(coup_objectif)

    return chess.Move.from_uci(coup_humain)


def _stockfish(fen: str, elo_cible: int = 1320) -> chess.Move:
    try:
        with Timeout(TIMEOUT_SECONDES):
            return _stockfish_logique(fen, elo_cible)
    except Timeout:
        return _coup_secours(fen)
