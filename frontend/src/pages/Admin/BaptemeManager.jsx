import { Button } from "react-bootstrap";
import { baptiserToutLeMonde, changerModeParrainage, obtenirModeParrainage } from "../../api/api_global";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { notifierSucces } from "../../notifications";

export default function BaptemeManager() {
    const queryClient = useQueryClient();
    const { data: parrainageActif } = useQuery({
        queryKey: ["modeParrainage"],
        queryFn: () => obtenirModeParrainage(),
    });

    const changerParrainage = async () => {
        const action = parrainageActif ? "Désactiver" : "Activer";
        if (!window.confirm(`${action} le mode parrainage ?`)) return;
        const res = await changerModeParrainage({ actif: !parrainageActif });
        if (res) notifierSucces(`Mode parrainage ${res.actif ? "activé" : "désactivé"}`);
        queryClient.invalidateQueries({ queryKey: ["modeParrainage"] });
    };

    const baptiserTous = async () => {
        if (window.confirm("Voulez vous vraiment marquer tous les utilisateurs comme baptisés ?"))
            if (window.confirm("Vraiment ? Ils auront accès à la PR et au Baptême sur le portail ?"))
                if (window.confirm("Vraiment sûr ?")) {
                    const res = await baptiserToutLeMonde();
                    if (res) notifierSucces("Tous les utilisateurs sont baptisés");
                    queryClient.invalidateQueries(["permissions"]);
                }
    };

    return (
        <>
            <Button
                variant="secondary"
                className="me-3"
                onClick={changerParrainage}
                disabled={parrainageActif === undefined}
            >
                {parrainageActif ? "Désactiver" : "Activer"} le mode parrainage
            </Button>
            <Button variant="secondary" onClick={baptiserTous}>
                Baptiser tous les utilisateurs
            </Button>
        </>
    );
}
