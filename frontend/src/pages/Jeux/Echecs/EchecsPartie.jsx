import { useState, useCallback, useRef, useEffect } from "react";
import { io } from "socket.io-client";
import { useParams, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Container, Alert, Button } from "react-bootstrap";
import { useProtected } from "../../../Protected";
import { getPartie, getCoupsLegaux } from "../../../api/api_echecs";
import { SOCKET_BASE_URL } from "../../../api/base";
import "../../../assets/styles/echecs.scss";

const BASE = "https://lichess1.org/assets/piece/cburnett/";
const IMG = {
    K: BASE + "wK.svg",
    Q: BASE + "wQ.svg",
    R: BASE + "wR.svg",
    B: BASE + "wB.svg",
    N: BASE + "wN.svg",
    P: BASE + "wP.svg",
    k: BASE + "bK.svg",
    q: BASE + "bQ.svg",
    r: BASE + "bR.svg",
    b: BASE + "bB.svg",
    n: BASE + "bN.svg",
    p: BASE + "bP.svg",
};

const PROMO = ["Q", "R", "B", "N"];
const PROMO_NOMS = { Q: "Dame", R: "Tour", B: "Fou", N: "Cavalier" };

function uciVersIdx(uci) {
    return (8 - parseInt(uci[1])) * 8 + (uci.charCodeAt(0) - 97);
}

/** Note l'instant de réception d'un état, à partir duquel décompter les pendules. */
const dater = (etat) => ({ ...etat, recu_a: performance.now() });

function texteFin({ statut, gagnant, raison_fin }) {
    if (statut === "annulee") return "Partie annulée : premier coup non joué à temps";
    if (statut === "pat") {
        if (raison_fin === "temps") return "Match nul : temps écoulé, mais matériel insuffisant pour mater";
        return raison_fin === "accord" ? "Match nul par accord mutuel" : "Match nul";
    }
    const raison = { temps: " au temps", abandon: " par abandon" }[raison_fin] ?? "";
    return gagnant === "blanc" ? `♔ Victoire des blancs${raison} !` : `♚ Victoire des noirs${raison} !`;
}

export default function EchecsPartie() {
    const { partieId } = useParams();
    const navigate = useNavigate();
    const { userData } = useProtected();
    const queryClient = useQueryClient();

    const socketRef = useRef(null);
    const coupsLegauxRef = useRef([]);
    const selectionRef = useRef(null);

    const [selection, setSelection] = useState(null);
    const [coupsLegaux, setCoupsLegaux] = useState([]);
    const [promotion, setPromotion] = useState(null);
    const [erreur, setErreur] = useState(null);
    const [coupEnCours, setCoupEnCours] = useState(false);
    const [actionEnCours, setActionEnCours] = useState(null); // 'abandon' | 'nulle' | 'accepterNulle' | null

    const setCoupsLegauxSync = (coups) => {
        coupsLegauxRef.current = coups;
        setCoupsLegaux(coups);
    };

    const setSelectionSync = (val) => {
        selectionRef.current = val;
        setSelection(val);
    };

    // Chargement initial (fallback), plus de refetchInterval : la suite vient du socket
    const { data: partie, isLoading } = useQuery({
        queryKey: ["echecs-partie", partieId],
        queryFn: async () => dater(await getPartie(partieId)),
    });

    // ── Connexion socket ──────────────────────────────────────────────
    useEffect(() => {
        const socket = io(`${SOCKET_BASE_URL}`, {
            withCredentials: true,
            transports: ["websocket"],
        });
        socketRef.current = socket;

        socket.on("connect", () => {
            socket.emit("echecs_rejoindre", { partie_id: partieId });
        });

        socket.on("echecs_etat", (nouvelEtat) => {
            queryClient.setQueryData(["echecs-partie", partieId], dater(nouvelEtat));
            setCoupEnCours(false);
            setActionEnCours(null);
            if (nouvelEtat.statut === "mat" || nouvelEtat.statut === "pat") {
                queryClient.invalidateQueries({ queryKey: ["echecs-leaderboard"] });
            }
        });

        socket.on("echecs_promotion", (data) => {
            setPromotion({ de: data.de, vers: data.vers });
            setCoupEnCours(false);
        });

        socket.on("echecs_erreur", (data) => {
            setErreur(data.erreur);
            setCoupEnCours(false);
            setActionEnCours(null);
        });

        return () => {
            socket.emit("echecs_quitter", { partie_id: partieId });
            socket.disconnect();
        };
    }, [partieId, queryClient]);

    // Quand une pendule arrive à zéro, on demande au serveur de constater la fin de la partie.
    // S'il répond qu'il reste quelques ms, son nouvel état relance ce minuteur.
    useEffect(() => {
        const h = partie?.horloge;
        const restant = h?.premier_coup_ms ?? (h?.en_marche ? h[`${h.en_marche}_ms`] : null);
        if (restant === null || restant === undefined) return;
        const attente = Math.max(0, restant - (performance.now() - partie.recu_a)) + 50;
        const minuteur = setTimeout(
            () => socketRef.current?.emit("echecs_verifier_temps", { partie_id: partieId }),
            attente,
        );
        return () => clearTimeout(minuteur);
    }, [partie, partieId]);

    const maCouleur = partie
        ? userData.id === partie.blanc_id
            ? "blanc"
            : userData.id === partie.noir_id
              ? "noir"
              : null
        : null;

    const onCaseClick = useCallback(
        async (idx) => {
            if (!maCouleur || !partie) return;
            if (maCouleur !== partie.trait) return;
            if (partie.statut !== "en_cours" && partie.statut !== "echec") return;
            if (coupEnCours) return;

            const piece = partie.plateau[String(idx)];

            if (selectionRef.current !== null && coupsLegauxRef.current.includes(idx)) {
                setCoupEnCours(true);
                setErreur(null);
                socketRef.current?.emit("echecs_coup", {
                    partie_id: partieId,
                    de: selectionRef.current,
                    vers: idx,
                });
                setSelectionSync(null);
                setCoupsLegauxSync([]);
                return;
            }

            if (piece && piece.couleur === maCouleur) {
                setSelectionSync(idx);
                setErreur(null);
                const data = await getCoupsLegaux(partieId, idx); // ponctuel, pas de polling → HTTP conservé
                setCoupsLegauxSync(data?.coups || []);
                return;
            }

            setSelectionSync(null);
            setCoupsLegauxSync([]);
        },
        [maCouleur, partie, partieId, coupEnCours],
    );

    const onPromotion = (piece) => {
        if (!promotion) return;
        setCoupEnCours(true);
        socketRef.current?.emit("echecs_coup", {
            partie_id: partieId,
            de: promotion.de,
            vers: promotion.vers,
            promotion: piece.toLowerCase(),
        });
        setPromotion(null);
    };

    const onAbandonner = () => {
        if (!window.confirm("Abandonner la partie ?")) return;
        setActionEnCours("abandon");
        setErreur(null);
        socketRef.current?.emit("echecs_abandonner", { partie_id: partieId });
    };

    const onProposerNulle = () => {
        setActionEnCours("nulle");
        setErreur(null);
        socketRef.current?.emit("echecs_proposer_nulle", { partie_id: partieId });
    };

    const onAccepterNulle = () => {
        setActionEnCours("accepterNulle");
        setErreur(null);
        socketRef.current?.emit("echecs_accepter_nulle", { partie_id: partieId });
    };

    if (isLoading || !partie) return <Container className="py-5 text-center">Chargement…</Container>;

    const estTerminee = !["en_cours", "echec"].includes(partie.statut);
    const monTour = maCouleur === partie.trait && !estTerminee;

    const eloBlancAffiche = (() => {
        if (!estTerminee || !partie.elo_variation) return partie.elo_blanc;
        if (partie.blanc_id === null) {
            const v = partie.elo_variation["ia"];
            return v ? v.avant : partie.elo_blanc;
        }
        const v = partie.elo_variation[String(partie.blanc_id)];
        return v ? v.avant : partie.elo_blanc;
    })();

    const eloNoirAffiche = (() => {
        if (!estTerminee || !partie.elo_variation) return partie.elo_noir;
        if (partie.noir_id === null) {
            const v = partie.elo_variation["ia"];
            return v ? v.avant : partie.elo_noir;
        }
        const v = partie.elo_variation[String(partie.noir_id)];
        return v ? v.avant : partie.elo_noir;
    })();

    const badge = (couleur, elo) => (
        <BadgeJoueur
            key={couleur}
            pseudo={partie[`${couleur}_pseudo`]}
            couleur={couleur}
            actif={partie.trait === couleur && !estTerminee}
            elo={elo}
            prises={partie.materiel?.[`prises_${couleur}`]}
            avantage={(partie.materiel?.avantage ?? 0) * (couleur === "blanc" ? 1 : -1)}
            horloge={partie.horloge}
            recuA={partie.recu_a}
        />
    );
    // Comme sur le plateau : l'adversaire en haut, moi en bas
    const badges = [badge("noir", eloNoirAffiche), badge("blanc", eloBlancAffiche)];
    if (maCouleur === "noir") badges.reverse();

    return (
        <Container className="echecs-partie">
            <div className="echecs-zone">
                <div className="echecs-zone-contenu">
                    <Plateau
                        plateau={partie.plateau}
                        selection={selection}
                        coupsLegaux={coupsLegaux}
                        dernierCoup={partie.dernier_coup}
                        maCouleur={maCouleur}
                        onCaseClick={onCaseClick}
                    />
                    <div className="echecs-sidebar d-flex flex-column align-items-center">
                        {/* Barre joueurs avec ELO */}
                        <div className="echecs-joueurs-bar mb-2">
                            {badges[0]}
                            <span className="echecs-vs">{partie.cadence ? `⏱ ${partie.cadence}` : "vs"}</span>
                            {badges[1]}
                        </div>

                        {/* Messages sous le plateau */}
                        <div
                            className="mt-2"
                            style={{ width: "100%", maxWidth: "calc(var(--taille-case, 60px) * 8 + 22px)" }}
                        >
                            {partie.statut === "echec" && (
                                <Alert variant="warning" className="py-1 px-2 mb-1 text-center small">
                                    ⚠ Échec !
                                </Alert>
                            )}
                            {partie.horloge?.premier_coup_ms != null && (
                                <Alert variant="info" className="py-1 px-2 mb-1 text-center small">
                                    Premier coup à jouer avant{" "}
                                    <Decompte ms={partie.horloge.premier_coup_ms} recuA={partie.recu_a} enMarche />
                                </Alert>
                            )}
                            {!monTour && !estTerminee && maCouleur && (
                                <Alert variant="secondary" className="py-1 px-2 mb-1 text-center small">
                                    En attente du coup adverse…
                                </Alert>
                            )}
                            {erreur && (
                                <Alert variant="danger" className="py-1 px-2 mb-1 text-center small">
                                    {erreur}
                                </Alert>
                            )}
                        </div>

                        {maCouleur && !estTerminee && (
                            <div className="d-flex gap-2 mt-2">
                                <Button
                                    className="flex-fill"
                                    variant="outline-danger"
                                    size="sm"
                                    onClick={onAbandonner}
                                    disabled={actionEnCours === "abandon"}
                                >
                                    Abandonner
                                </Button>

                                {partie.mode === "humain" && (
                                    <>
                                        {partie.nulle_proposee_par && partie.nulle_proposee_par !== userData.id ? (
                                            <Button
                                                className="flex-fill"
                                                variant="outline-success"
                                                size="sm"
                                                onClick={onAccepterNulle}
                                                disabled={actionEnCours === "accepterNulle"}
                                            >
                                                Accepter la nulle
                                            </Button>
                                        ) : (
                                            <Button
                                                className="flex-fill"
                                                variant="outline-secondary"
                                                size="sm"
                                                onClick={onProposerNulle}
                                                disabled={
                                                    actionEnCours === "nulle" ||
                                                    partie.nulle_proposee_par === userData.id
                                                }
                                            >
                                                {partie.nulle_proposee_par === userData.id
                                                    ? "Nulle proposée…"
                                                    : "Proposer nulle"}
                                            </Button>
                                        )}
                                    </>
                                )}
                            </div>
                        )}

                        {/* Game over */}
                        {estTerminee && (
                            <div
                                className="text-center mt-1"
                                style={{ width: "100%", maxWidth: "calc(var(--taille-case, 52px) * 8 + 22px)" }}
                            >
                                <div
                                    className="py-1 px-3 mb-1"
                                    style={{
                                        background: "rgba(var(--bs-success-rgb), 0.1)",
                                        border: "1px solid var(--bs-success)",
                                        borderRadius: 8,
                                        fontSize: "1rem",
                                    }}
                                >
                                    {texteFin(partie)}
                                </div>

                                {partie.elo_variation &&
                                    (() => {
                                        const variation = partie.elo_variation[String(userData.id)];
                                        if (!variation) return null;
                                        const diff = variation.apres - variation.avant;
                                        return (
                                            <div className="mb-1" style={{ fontSize: "0.85rem" }}>
                                                ELO : {variation.avant} → <strong>{variation.apres}</strong>
                                                <span style={{ color: diff >= 0 ? "green" : "red", marginLeft: 4 }}>
                                                    ({diff >= 0 ? "+" : ""}
                                                    {diff})
                                                </span>
                                            </div>
                                        );
                                    })()}
                            </div>
                        )}

                        <Button
                            className="mt-2"
                            size="sm"
                            variant={estTerminee ? "primary" : "link"}
                            onClick={() => navigate("/jeux/echecs")}
                        >
                            Retour au lobby
                        </Button>
                    </div>
                </div>
            </div>

            {/* Modal promotion */}
            {promotion && (
                <div className="echecs-promo-overlay">
                    <div className="echecs-promo-modal">
                        <h5 className="mb-3">Promotion du pion</h5>
                        <div className="echecs-promo-choix">
                            {PROMO.map((p) => (
                                <button
                                    key={p}
                                    className="echecs-promo-btn"
                                    title={PROMO_NOMS[p]}
                                    onClick={() => onPromotion(p)}
                                >
                                    <img src={IMG[maCouleur === "blanc" ? p : p.toLowerCase()]} alt={PROMO_NOMS[p]} />
                                </button>
                            ))}
                        </div>
                    </div>
                </div>
            )}
        </Container>
    );
}

/** Pièces prises par un joueur, regroupées par type, et son avantage matériel s'il est devant. */
function PiecesPrises({ prises = [], avantage = 0 }) {
    const groupes = [...new Set(prises)].map((piece) => [piece, prises.filter((p) => p === piece).length]);
    return (
        <div className="echecs-prises">
            {groupes.map(([piece, nb]) => (
                <span key={piece} className="echecs-prises-groupe">
                    {Array.from({ length: nb }, (_, i) => (
                        <img key={i} src={IMG[piece]} alt={i === 0 ? `${nb} × ${piece}` : ""} draggable={false} />
                    ))}
                </span>
            ))}
            {avantage > 0 && <span className="echecs-avantage">+{avantage}</span>}
        </div>
    );
}

function formatTemps(ms) {
    const secondes = Math.floor(ms / 1000);
    const texte = `${Math.floor(secondes / 60)}:${String(secondes % 60).padStart(2, "0")}`;
    // Les dixièmes ne servent que dans l'urgence
    return ms < 10000 && ms > 0 ? `${texte}.${Math.floor((ms % 1000) / 100)}` : texte;
}

/** Temps restant, décompté localement depuis la réception du dernier état du serveur. */
function Decompte({ ms, recuA, enMarche }) {
    const [maintenant, setMaintenant] = useState(recuA);
    useEffect(() => {
        if (!enMarche) return;
        const intervalle = setInterval(() => setMaintenant(performance.now()), 100);
        return () => clearInterval(intervalle);
    }, [enMarche]);

    const restant = enMarche ? Math.max(0, ms - Math.max(0, maintenant - recuA)) : ms;
    return <span className={`echecs-decompte ${restant < 20000 ? "urgent" : ""}`}>{formatTemps(restant)}</span>;
}

function BadgeJoueur({ pseudo, couleur, actif, elo, prises, avantage, horloge, recuA }) {
    const nomAffiche = pseudo || "…";
    const isStockfish = nomAffiche === "Stockfish";
    return (
        <div className="echecs-joueur">
            <div className={`echecs-badge-joueur ${actif ? "actif" : ""}`}>
                <span className={`echecs-point-couleur ${couleur}`} />
                <span>
                    {isStockfish ? "🤖 " : ""}
                    {nomAffiche}
                </span>
                {elo !== undefined && elo !== null && <span className="echecs-elo-badge">{elo}</span>}
                {actif && <span className="echecs-pulse" />}
            </div>
            {horloge && (
                <div className={`echecs-horloge ${horloge.en_marche === couleur ? "en-marche" : ""}`}>
                    <Decompte ms={horloge[`${couleur}_ms`]} recuA={recuA} enMarche={horloge.en_marche === couleur} />
                </div>
            )}
            <PiecesPrises prises={prises} avantage={avantage} />
        </div>
    );
}

function Plateau({ plateau, selection, coupsLegaux, dernierCoup, maCouleur, onCaseClick }) {
    const indices =
        maCouleur === "noir" ? Array.from({ length: 64 }, (_, i) => 63 - i) : Array.from({ length: 64 }, (_, i) => i);

    const rangs = maCouleur === "noir" ? [1, 2, 3, 4, 5, 6, 7, 8] : [8, 7, 6, 5, 4, 3, 2, 1];
    const cols = maCouleur === "noir" ? "hgfedcba" : "abcdefgh";

    let dernierDe = null,
        dernierVers = null;
    if (dernierCoup?.length >= 4) {
        dernierDe = uciVersIdx(dernierCoup.slice(0, 2));
        dernierVers = uciVersIdx(dernierCoup.slice(2, 4));
    }

    return (
        <div className="echecs-plateau-wrapper">
            <div className="echecs-rangs">
                {rangs.map((r) => (
                    <div key={r} className="echecs-rang-label">
                        {r}
                    </div>
                ))}
            </div>
            <div>
                <div className="echecs-plateau">
                    {indices.map((i) => {
                        const row = Math.floor(i / 8);
                        const col = i % 8;
                        const piece = plateau[String(i)];
                        const classes = [
                            "echecs-case",
                            (row + col) % 2 === 0 ? "claire" : "sombre",
                            i === selection ? "selectionnee" : "",
                            i === dernierDe ? "dernier-de" : "",
                            i === dernierVers ? "dernier-vers" : "",
                            coupsLegaux.includes(i) && piece ? "prise-legale" : "",
                            coupsLegaux.includes(i) && !piece ? "coup-legal" : "",
                        ]
                            .filter(Boolean)
                            .join(" ");

                        return (
                            <div
                                key={i}
                                className={classes}
                                role="button"
                                tabIndex={0}
                                onClick={() => onCaseClick(i)}
                                onKeyDown={() => onCaseClick(i)}
                            >
                                {piece && (
                                    <img
                                        className="echecs-piece"
                                        src={IMG[piece.piece]}
                                        alt={piece.piece}
                                        draggable={false}
                                    />
                                )}
                            </div>
                        );
                    })}
                </div>
                <div className="echecs-cols">
                    {cols.split("").map((c) => (
                        <div key={c} className="echecs-col-label">
                            {c}
                        </div>
                    ))}
                </div>
            </div>
        </div>
    );
}
