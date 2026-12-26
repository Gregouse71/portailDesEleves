import { useState, useEffect, useRef } from "react";
import { io } from "socket.io-client";
import { useNavigate } from "react-router-dom";
import { Alert, Button, Container, Modal } from "react-bootstrap";
import { useProtected } from "../../../Protected";
import { SOCKET_BASE_URL } from "../../../api/base";
import Leaderboard from "../../../components/elements/Leaderboard";
import "../../../assets/styles/echecs.scss";
import JeuxTemplate from "../../../components/templates/JeuxTemplate";

// Doit rester cohérent avec CADENCES dans services_echecs.py
const CADENCES = [null, "1+0", "3+2", "5+0", "10+0", "15+10", "30+0"];

function Cadence({ cadence }) {
    return <span className="echecs-elo-badge ms-2">{cadence ? `⏱ ${cadence}` : "Sans pendule"}</span>;
}

export default function EchecsLobby() {
    const navigate = useNavigate();
    const { userData } = useProtected();

    const socketRef = useRef(null);

    const [defisData, setDefisData] = useState(null);
    const [eloData, setEloData] = useState(null);
    const [creationEnCours, setCreationEnCours] = useState(false);
    const [annulationEnCours, setAnnulationEnCours] = useState(false);
    const [acceptationEnCours, setAcceptationEnCours] = useState(null); // id du défi en cours d'acceptation
    const [erreur, setErreur] = useState(null);
    const [choixCadence, setChoixCadence] = useState(false); // fenêtre ouverte par « Lancer un défi »

    useEffect(() => {
        const socket = io(`${SOCKET_BASE_URL}`, {
            withCredentials: true,
            transports: ["websocket"],
        });
        socketRef.current = socket;

        socket.on("connect", () => {
            socket.emit("echecs_lobby_rejoindre");
        });

        socket.on("echecs_defis", (data) => {
            setDefisData(data);
            setAcceptationEnCours(null);
            setAnnulationEnCours(false);
            setCreationEnCours(false);
        });

        socket.on("echecs_leaderboard", (data) => setEloData(data));

        socket.on("echecs_lobby_maj", () => {
            socket.emit("echecs_lobby_demander_maj");
        });

        socket.on("echecs_defi_cree", (data) => {
            setCreationEnCours(false);
            if (data?.partie_id) navigate(`/jeux/echecs/partie/${data.partie_id}`);
        });

        // Mon défi vient d'être accepté par quelqu'un
        socket.on("echecs_defi_accepte", (data) => navigate(`/jeux/echecs/partie/${data.partie_id}`));

        // Je viens d'accepter le défi de quelqu'un
        socket.on("echecs_defi_accepte_moi", (data) => {
            setAcceptationEnCours(null);
            if (data?.partie_id) navigate(`/jeux/echecs/partie/${data.partie_id}`);
        });

        socket.on("echecs_erreur", (data) => {
            setErreur(data.erreur);
            setCreationEnCours(false);
            setAnnulationEnCours(false);
            setAcceptationEnCours(null);
        });

        return () => {
            if (socket.connected) {
                socket.emit("echecs_lobby_quitter");
            }
            socket.disconnect();
        };
    }, [navigate]);

    const creerDefi = (body) => {
        setErreur(null);
        setChoixCadence(false);
        setCreationEnCours(true);
        socketRef.current?.emit("echecs_lobby_creer_defi", body);
    };

    const annulerDefi = (id) => {
        setAnnulationEnCours(true);
        socketRef.current?.emit("echecs_lobby_annuler_defi", { defi_id: id });
    };

    const accepterDefi = (id) => {
        setErreur(null);
        setAcceptationEnCours(id);
        socketRef.current?.emit("echecs_lobby_accepter_defi", { defi_id: id });
    };

    if (!defisData) return <Container className="py-5 text-center">Chargement…</Container>;

    const { ouverts, recus, le_mien, parties } = defisData;
    const partieIA = parties.find((p) => p.mode === "ia");

    return (
        <JeuxTemplate
            titre="♟ Échecs"
            classeContainer="echecs-lobby-container"
            fluid
            contenu={
                <div className="row g-4">
                    <Modal show={choixCadence} onHide={() => setChoixCadence(false)} centered size="sm">
                        <Modal.Header closeButton>
                            <Modal.Title as="h5">Choisis une cadence</Modal.Title>
                        </Modal.Header>
                        <Modal.Body>
                            <div className="echecs-cadences">
                                {CADENCES.map((cadence) => (
                                    <button
                                        key={cadence ?? "aucune"}
                                        type="button"
                                        className="echecs-cadence"
                                        onClick={() => creerDefi({ mode: "humain", cadence })}
                                    >
                                        {cadence ?? "Sans pendule"}
                                    </button>
                                ))}
                            </div>
                            <p className="text-muted small text-center mt-3 mb-0">
                                Minutes par joueur + secondes ajoutées à chaque coup
                            </p>
                        </Modal.Body>
                    </Modal>

                    {/* ── Colonne gauche : jeu ── */}
                    <div className="col-lg-6">
                        {erreur && (
                            <Alert variant="danger" dismissible onClose={() => setErreur(null)} className="py-2">
                                {erreur}
                            </Alert>
                        )}

                        {/* Boutons de lancement */}
                        <div className="echecs-section mb-3">
                            <h5>Jouer</h5>
                            <div className="d-flex gap-3 flex-wrap">
                                {/* Défi ouvert ou annulation */}
                                {le_mien ? (
                                    <div className="d-flex align-items-center gap-2 flex-grow-1">
                                        <span className="text-muted small">
                                            Défi ouvert en attente d&apos;un adversaire…
                                            <Cadence cadence={le_mien.cadence} />
                                        </span>
                                        <Button
                                            variant="outline-danger"
                                            size="sm"
                                            onClick={() => annulerDefi(le_mien.id)}
                                            disabled={annulationEnCours}
                                        >
                                            Annuler
                                        </Button>
                                    </div>
                                ) : (
                                    <Button
                                        variant="primary"
                                        size="lg"
                                        disabled={creationEnCours}
                                        onClick={() => setChoixCadence(true)}
                                    >
                                        {creationEnCours ? "Envoi…" : "⚔️ Lancer un défi"}
                                    </Button>
                                )}

                                {/* Contre l'IA */}
                                <Button
                                    variant="outline-secondary"
                                    size="lg"
                                    disabled={creationEnCours}
                                    onClick={() =>
                                        partieIA
                                            ? navigate(`/jeux/echecs/partie/${partieIA.id}`)
                                            : creerDefi({ mode: "ia", niveau_ia: 10 })
                                    }
                                >
                                    🤖 {partieIA ? "Reprendre contre l'IA" : "Jouer contre l'IA"}
                                </Button>
                            </div>
                        </div>

                        {/* Parties en cours */}
                        {parties.length > 0 && (
                            <div className="echecs-section mb-3">
                                <h5>Mes parties en cours</h5>
                                {parties.map((p) => (
                                    <div key={p.id} className={`echecs-defi-card ${p.mon_tour ? "mien" : ""}`}>
                                        <div>
                                            <span className={`echecs-point-couleur d-inline-block ${p.ma_couleur}`} />
                                            <strong className="ms-2">{p.adversaire_pseudo}</strong>
                                            <Cadence cadence={p.cadence} />
                                            <small className="text-muted ms-2">
                                                {p.mon_tour ? "À toi de jouer" : "En attente de l'adversaire"}
                                            </small>
                                        </div>
                                        <Button
                                            variant={p.mon_tour ? "primary" : "outline-secondary"}
                                            size="sm"
                                            onClick={() => navigate(`/jeux/echecs/partie/${p.id}`)}
                                        >
                                            {p.mon_tour ? "Jouer" : "Voir"}
                                        </Button>
                                    </div>
                                ))}
                            </div>
                        )}

                        {/* Défis reçus */}
                        {recus.length > 0 && (
                            <div className="echecs-section mb-3">
                                <h5>Défis reçus</h5>
                                {recus.map((d) => (
                                    <div
                                        key={d.id}
                                        className="echecs-defi-card recu d-flex align-items-center justify-content-between"
                                    >
                                        <span>
                                            <strong>{d.createur_pseudo}</strong> te défie !
                                            <Cadence cadence={d.cadence} />
                                        </span>
                                        <Button
                                            variant="success"
                                            size="sm"
                                            disabled={acceptationEnCours === d.id || d.bloque}
                                            onClick={() => accepterDefi(d.id)}
                                        >
                                            {d.bloque ? "Partie déjà en cours" : "Accepter"}
                                        </Button>
                                    </div>
                                ))}
                            </div>
                        )}

                        {/* Défis ouverts */}
                        <div className="echecs-section">
                            <h5>Défis ouverts</h5>
                            {ouverts.length === 0 ? (
                                <p className="text-muted">Aucun défi en attente.</p>
                            ) : (
                                ouverts.map((d) => (
                                    <div
                                        key={d.id}
                                        className="echecs-defi-card ouvert d-flex align-items-center justify-content-between"
                                    >
                                        <div>
                                            <strong>{d.createur_pseudo}</strong>
                                            <Cadence cadence={d.cadence} />
                                            <small className="text-muted ms-2">
                                                {new Date(d.cree_le).toLocaleTimeString()}
                                            </small>
                                        </div>
                                        <Button
                                            variant="primary"
                                            size="sm"
                                            disabled={acceptationEnCours === d.id || d.bloque}
                                            onClick={() => accepterDefi(d.id)}
                                        >
                                            {d.bloque ? "Partie déjà en cours" : "Accepter"}
                                        </Button>
                                    </div>
                                ))
                            )}
                        </div>
                    </div>

                    {/* ── Colonne droite : classement ELO ── */}
                    <div className="col-lg-6">
                        {!eloData ? (
                            <Leaderboard title="🏆 Classement ELO" isLoading />
                        ) : (
                            <>
                                <Leaderboard
                                    title="🏆 Classement ELO"
                                    isLoading={false}
                                    data={eloData.top10.map((e) => ({ ...e, id: e.utilisateur_id }))}
                                    format={[
                                        { nom: "ELO", scoreKey: "rating", formatScore: (s) => <strong>{s}</strong> },
                                        { nom: "Parties", scoreKey: "nb_parties", formatScore: (s) => s },
                                    ]}
                                    titleRow
                                />

                                {eloData.mon_elo && (
                                    <div className="text-center mt-3">
                                        <Button
                                            variant="outline-secondary"
                                            title="Mes stats"
                                            onClick={() => navigate(`/jeux/echecs/stats/${userData.id}`)}
                                        >
                                            <img src="/assets/icons/stats.svg" alt="mes stats" className="theme-icon" />
                                        </Button>
                                    </div>
                                )}

                                {!eloData.mon_elo && (
                                    <p className="text-muted small mt-2 text-center">
                                        Joue ta première partie pour apparaître au classement !
                                    </p>
                                )}

                                {eloData.mon_elo && !eloData.eligible && (
                                    <p className="text-muted small mt-2 text-center">
                                        Joue plus de parties pour apparaître au classement.
                                    </p>
                                )}

                                {eloData.eligible && !eloData.dans_top10 && (
                                    <div className="echecs-ma-position mt-2">
                                        <span className="text-muted">Ma position : </span>
                                        <strong>#{eloData.ma_position}</strong>
                                        <span className="ms-2 text-muted">
                                            — {eloData.mon_elo.rating} ELO (top {eloData.mon_percentile}%)
                                        </span>
                                    </div>
                                )}
                            </>
                        )}
                    </div>
                </div>
            }
        />
    );
}
