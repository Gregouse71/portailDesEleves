import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Alert, Container, Table } from "react-bootstrap";
import { getStats } from "../../../api/api_echecs";
import JeuxTemplate from "../../../components/templates/JeuxTemplate";
import CourbeElo from "./CourbeElo";
import "../../../assets/styles/echecs.scss";

const CATEGORIES = [
    ["total", "Toutes"],
    ["blanc", "Avec les blancs"],
    ["noir", "Avec les noirs"],
    ["humain", "Contre d'autres joueurs"],
    ["ia", "Contre l'IA"],
];

const nbParties = (b) => b.victoire + b.nulle + b.defaite;

function Tuile({ titre, valeur }) {
    return (
        <div className="echecs-section echecs-tuile">
            <h5>{titre}</h5>
            <span>{valeur ?? "–"}</span>
        </div>
    );
}

export default function EchecsStats() {
    const { utilisateurId } = useParams();
    const { data, isLoading, isError } = useQuery({
        queryKey: ["echecs-stats", utilisateurId],
        queryFn: () => getStats(utilisateurId),
    });

    if (isLoading) return <Container className="py-5 text-center">Chargement…</Container>;
    if (isError)
        return (
            <Container className="py-5">
                <Alert variant="danger">Impossible de charger ces statistiques.</Alert>
            </Container>
        );

    const { joueur, elo, elo_max, bilan, historique } = data;

    return (
        <JeuxTemplate
            titre={
                <>
                    <img src="/assets/icons/stats.svg" alt="" width={36} className="theme-icon pe-none me-2" />
                    {joueur.prenom} {joueur.nom}
                </>
            }
            classeContainer="echecs-lobby-container"
            fluid
            contenu={
                <>
                    <div className="mb-3">
                        <Link to="/jeux/echecs" className="see-more-link">
                            ← Retour au lobby
                        </Link>
                    </div>

                    <div className="echecs-tuiles mb-3">
                        <Tuile titre="ELO actuel" valeur={elo} />
                        <Tuile titre="Record" valeur={elo_max} />
                        <Tuile titre="Parties" valeur={nbParties(bilan.total)} />
                    </div>

                    <div className="echecs-section mb-3">
                        <h5>Évolution de l&apos;ELO</h5>
                        {historique.length >= 2 ? (
                            <CourbeElo historique={historique} />
                        ) : (
                            <p className="text-muted mb-0">
                                Encore quelques parties avant de pouvoir tracer la courbe : les premières ne comptent
                                pas, l&apos;ELO n&apos;y est pas encore stable.
                            </p>
                        )}
                    </div>

                    <div className="echecs-section">
                        <h5>Bilan</h5>
                        <Table responsive className="echecs-elo-table mb-0">
                            <thead>
                                <tr>
                                    <th>Parties</th>
                                    <th>V</th>
                                    <th>N</th>
                                    <th>D</th>
                                </tr>
                            </thead>
                            <tbody>
                                {CATEGORIES.map(([cle, nom]) => (
                                    <tr key={cle}>
                                        <td>{nom}</td>
                                        <td>{bilan[cle].victoire}</td>
                                        <td>{bilan[cle].nulle}</td>
                                        <td>{bilan[cle].defaite}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </Table>
                    </div>
                </>
            }
        />
    );
}
