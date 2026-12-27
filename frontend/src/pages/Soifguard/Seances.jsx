import { useQuery } from "@tanstack/react-query";
import { Table } from "react-bootstrap";
import { listeSeances } from "../../api/api_soifguard";

const NOMS = { octo: "Octo", biero: "Biero" };

const formatDate = (date) =>
    new Date(`${date}T12:00`).toLocaleDateString("fr-FR", {
        weekday: "long",
        day: "numeric",
        month: "long",
        year: "numeric",
    });

const formatEuros = (somme) => somme.toLocaleString("fr-FR", { style: "currency", currency: "EUR" });

export default function Seances({ categorie }) {
    const {
        data: seances = [],
        isLoading,
        error,
    } = useQuery({
        queryKey: ["seances", categorie],
        queryFn: () => listeSeances(categorie),
    });

    return (
        <div className="main-content flex-column">
            <div>
                <h2>Séances de vente</h2>
                <p className="text-muted mb-0">Total des consommations par {categorie}</p>
            </div>
            <Table responsive hover>
                <thead>
                    <tr>
                        <th>Séance</th>
                        <th className="text-end">Ventes</th>
                        <th className="text-end">Total</th>
                    </tr>
                </thead>
                <tbody>
                    {seances.map((seance) => (
                        <tr key={seance.date}>
                            <td>
                                {NOMS[categorie]} du {formatDate(seance.date)}
                            </td>
                            <td className="text-end">{seance.ventes}</td>
                            <td className="text-end fw-bold">{formatEuros(seance.total)}</td>
                        </tr>
                    ))}
                    {seances.length === 0 && (
                        <tr>
                            <td colSpan="3">
                                {isLoading
                                    ? "Chargement..."
                                    : error
                                      ? error.message
                                      : "Aucune séance sur cette période"}
                            </td>
                        </tr>
                    )}
                </tbody>
            </Table>
        </div>
    );
}
