import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import SwaggerUI from "swagger-ui-react";
import "swagger-ui-react/swagger-ui.css";
import "../../assets/styles/cle_api.scss";
import { Card, Table, Button, Form, Alert, Badge, Container, Tabs, Tab } from "react-bootstrap";
import { listerCles, creerCle, revoquerCle, obtenirSwagger } from "../../api/api_cles";

// Page d'information sur l'API et les clés d'API

export default function CleApi() {
    const queryClient = useQueryClient();
    const [nouveauNom, setNouveauNom] = useState("");
    const [valeurCreee, setValeurCreee] = useState(null);
    const [erreur, setErreur] = useState(null);

    const { data: donneesCles, isPending } = useQuery({
        queryKey: ["cles"],
        queryFn: () => listerCles({}),
    });
    const { data: apiSpec, isPending: isPendingSpec } = useQuery({
        queryKey: ["apispec"],
        queryFn: () => obtenirSwagger({}),
    });

    const creation = useMutation({
        mutationFn: async (nom) => creerCle({ nom }),
        onSuccess: (data) => {
            if (!data) {
                setErreur("Impossible de créer la clé (limite atteinte ou nom invalide).");
                return;
            }
            setValeurCreee(data.valeur);
            setNouveauNom("");
            setErreur(null);
            queryClient.invalidateQueries({ queryKey: ["cles"] });
        },
        onError: (e) => setErreur(e.message),
    });

    const revocation = useMutation({
        mutationFn: (id) => revoquerCle(id),
        onSuccess: () => queryClient.invalidateQueries({ queryKey: ["cles"] }),
        onError: (e) => setErreur(e.message),
    });

    if (isPending || isPendingSpec) return <p>Chargement...</p>;

    const cles = donneesCles?.cles ?? [];
    const eligible = donneesCles?.eligible_api ?? false;

    const actives = cles.filter((cle) => cle.active);
    const anciennes = cles.filter((cle) => !cle.active);

    const tableau = (liste, vide, finDeLigne) => (
        <Table responsive striped hover>
            <thead>
                <tr>
                    <th>Nom</th>
                    <th>Créée le</th>
                    <th>Dernière utilisation</th>
                    <th>Appels</th>
                    <th>Expire le</th>
                    <th></th>
                </tr>
            </thead>
            <tbody>
                {liste.map((cle) => (
                    <tr key={cle.id}>
                        <td>{cle.nom}</td>
                        <td>{cle.created_at.slice(0, 10)}</td>
                        <td>{cle.last_used_at?.slice(0, 10) ?? "jamais"}</td>
                        <td>{cle.use_count}</td>
                        <td>{cle.expires_on.slice(0, 10)}</td>
                        <td>{finDeLigne(cle)}</td>
                    </tr>
                ))}
                {liste.length === 0 && (
                    <tr>
                        <td colSpan={6} className="text-center text-muted">
                            {vide}
                        </td>
                    </tr>
                )}
            </tbody>
        </Table>
    );

    const copier = async () => {
        try {
            await navigator.clipboard.writeText(valeurCreee);
        } catch {
            // presse-papiers indisponible : la clé reste affichée
        }
    };

    return (
        <Container className="py-4">
            <h1 className="mb-3">Accès à l&apos;API</h1>
            <Card className="mb-3">
                <Card.Header>Mes clés d&apos;API</Card.Header>
                <Card.Body>
                    <div className="mb-2">
                        Une clé personnelle permet aux outils des élèves (Equipaps, Pain de Mine, OpenFlow...) de
                        récupérer la base élèves depuis le portail : identifiant, login, prénom, nom, email, promotion,
                        cycle et photo. La clé est affichée <b>une seule fois</b> à la création, garde-la précieusement,
                        et révoque-la si elle fuit. Un outil l&apos;envoie dans l&apos;en-tête <code>X-API-Key</code>.
                    </div>

                    {!eligible && (
                        <Alert variant="info" className="mb-0">
                            La création de clés d&apos;API nécessite l&apos;autorisation du VP Geek. Tu ne possèdes pas
                            encore cette autorisation.
                        </Alert>
                    )}

                    {eligible && valeurCreee && (
                        <Alert variant="success">
                            <Alert.Heading>Clé créée : copie-la maintenant !</Alert.Heading>
                            <p className="mb-2">
                                Elle ne sera <b>plus jamais affichée</b> :
                                <code className="ms-2 user-select-all">{valeurCreee}</code>
                            </p>
                            <Button size="sm" onClick={copier}>
                                Copier
                            </Button>
                            <Button
                                size="sm"
                                variant="outline-success"
                                className="ms-2"
                                onClick={() => setValeurCreee(null)}
                            >
                                J&apos;ai copié ma clé
                            </Button>
                        </Alert>
                    )}

                    {erreur && (
                        <Alert variant="danger" onClose={() => setErreur(null)} dismissible>
                            {erreur}
                        </Alert>
                    )}

                    {eligible && (
                        <>
                            <Form
                                className="d-flex gap-2 mb-3"
                                onSubmit={(e) => {
                                    e.preventDefault();
                                    creation.mutate(nouveauNom);
                                }}
                            >
                                <Form.Control
                                    type="text"
                                    placeholder="Nom de la clé"
                                    value={nouveauNom}
                                    onChange={(e) => setNouveauNom(e.target.value)}
                                    maxLength={100}
                                    required
                                    className="flex-grow-1"
                                />
                                <Button
                                    type="submit"
                                    disabled={creation.isPending || !nouveauNom.trim() || actives.length >= 3}
                                    className="text-nowrap"
                                >
                                    {creation.isPending ? "Création..." : "Créer une clé"}
                                </Button>
                            </Form>
                            <Tabs defaultActiveKey="actives" className="mb-3">
                                <Tab eventKey="actives" title={`Clés actives (${actives.length})`}>
                                    {tableau(actives, "Aucune clé active.", (cle) => (
                                        <Button
                                            size="sm"
                                            variant="outline-danger"
                                            disabled={revocation.isPending}
                                            onClick={() => revocation.mutate(cle.id)}
                                        >
                                            Révoquer
                                        </Button>
                                    ))}
                                </Tab>
                                <Tab eventKey="anciennes" title={`Révoquées et expirées (${anciennes.length})`}>
                                    {tableau(anciennes, "Aucune clé révoquée ou expirée.", (cle) => (
                                        <Badge bg="secondary">{cle.revoked ? "révoquée" : "expirée"}</Badge>
                                    ))}
                                </Tab>
                            </Tabs>
                        </>
                    )}
                </Card.Body>
            </Card>

            {eligible && <SwaggerUI spec={apiSpec} />}
        </Container>
    );
}
