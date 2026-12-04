import { useState } from "react";
import { Badge, Button, Card, Col, Form, Row, ListGroup } from "react-bootstrap";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useProtected } from "../../Protected";
import {
    obtenirCotisationsAsso,
    creerNouvelleCotisation,
    modifierCotisation,
    supprimerCotisation,
    ajouterMembreCotisation,
    supprimerMembreCotisation,
    exporterMembresCotisation,
} from "../../api/modules/api_cotisations";
import { obtenirDataUser } from "../../api/api_utilisateurs";
import DropdownEditer from "../../components/elements/DropdownEditer";
import Autocomplete from "../../components/elements/Autocompletion";
import OngletTemplate from "../../components/templates/OngletTemplate";

const format_date = (s) => (s ? new Date(s).toLocaleDateString("fr-FR") : "Non précisé");

function Cotisant({ userId, onRemove }) {
    const { data } = useQuery({
        queryKey: ["donneesUtilisateur", userId],
        queryFn: () => obtenirDataUser(userId),
    });

    if (!data)
        return (
            <ListGroup.Item className="d-flex justify-content-between align-items-center py-1 text-muted small">
                ...
            </ListGroup.Item>
        );

    return (
        <ListGroup.Item className="d-flex justify-content-between align-items-center py-1">
            <div>
                {data.prenom} {data.nom} {data.cycle}
                {data.promotion}
            </div>
            <Button variant="danger" className="p-0" onClick={onRemove}>
                &times;
            </Button>
        </ListGroup.Item>
    );
}

function CotisationCard({ isNew, id, association_id, canModify, cotisationData, stopCreating }) {
    const queryClient = useQueryClient();
    const [isModifying, setIsModifying] = useState(isNew);
    const [showMembres, setShowMembres] = useState(false);

    const [formState, setFormState] = useState(
        isNew
            ? {
                  nom: "",
                  date_debut: "",
                  date_fin: "",
              }
            : {
                  nom: cotisationData.nom,
                  date_debut: cotisationData.date_debut,
                  date_fin: cotisationData.date_fin,
              },
    );

    const mutation = useMutation({
        mutationFn: async () => {
            if (isNew) {
                await creerNouvelleCotisation(association_id, formState);
            } else {
                await modifierCotisation(association_id, id, formState);
            }
        },
        onSuccess: () => {
            queryClient.invalidateQueries(["cotisations_asso", association_id]);
            if (isNew) {
                stopCreating();
            } else {
                setIsModifying(false);
            }
        },
    });

    const deleteMutation = useMutation({
        mutationFn: async () => {
            await supprimerCotisation(association_id, id);
        },
        onSuccess: () => {
            queryClient.invalidateQueries(["cotisations_asso", association_id]);
        },
    });

    const addMemberMutation = useMutation({
        mutationFn: async (user_id) => {
            await ajouterMembreCotisation(association_id, id, user_id);
        },
        onSuccess: () => {
            queryClient.invalidateQueries(["cotisations_asso", association_id]);
        },
    });

    const removeMemberMutation = useMutation({
        mutationFn: async (user_id) => {
            await supprimerMembreCotisation(association_id, id, user_id);
        },
        onSuccess: () => {
            queryClient.invalidateQueries(["cotisations_asso", association_id]);
        },
    });

    if (isModifying) {
        return (
            <Card className="mb-3">
                <Card.Body>
                    <Card.Title>{isNew ? "Créer une cotisation" : "Modifier la cotisation"}</Card.Title>
                    <Form>
                        <Form.Group className="mb-3">
                            <Form.Label>Nom de la cotisation</Form.Label>
                            <Form.Control
                                type="text"
                                value={formState.nom}
                                onChange={(e) => setFormState({ ...formState, nom: e.target.value })}
                                placeholder="ex: Cotisation Annuelle 2026"
                            />
                        </Form.Group>
                        <Row className="mb-3">
                            <Col>
                                <Form.Group>
                                    <Form.Label>Date de début</Form.Label>
                                    <Form.Control
                                        type="date"
                                        value={formState.date_debut}
                                        onChange={(e) => setFormState({ ...formState, date_debut: e.target.value })}
                                    />
                                </Form.Group>
                            </Col>
                            <Col>
                                <Form.Group>
                                    <Form.Label>Date de fin</Form.Label>
                                    <Form.Control
                                        type="date"
                                        value={formState.date_fin}
                                        onChange={(e) => setFormState({ ...formState, date_fin: e.target.value })}
                                    />
                                </Form.Group>
                            </Col>
                        </Row>
                        <div className="d-flex gap-2">
                            <Button
                                variant="success"
                                onClick={mutation.mutate}
                                disabled={!formState.nom || !formState.date_debut || !formState.date_fin}
                            >
                                Valider
                            </Button>
                            <Button
                                variant="secondary"
                                onClick={() => {
                                    if (isNew) {
                                        stopCreating();
                                    } else {
                                        setIsModifying(false);
                                    }
                                }}
                            >
                                Annuler
                            </Button>
                        </div>
                    </Form>
                </Card.Body>
            </Card>
        );
    }

    const today = new Date().toISOString().split("T")[0];
    const isActive = cotisationData.date_debut <= today && today <= cotisationData.date_fin;

    return (
        <Card className="mb-3">
            <Card.Body>
                <div className="d-flex justify-content-between align-items-start">
                    <div>
                        <Card.Title className="mb-1 d-flex align-items-center gap-2">
                            {cotisationData.nom}
                            {isActive ? <Badge bg="success">Active</Badge> : <Badge bg="secondary">Inactive</Badge>}
                        </Card.Title>
                        <div className="text-muted small mb-2">
                            Du {format_date(cotisationData.date_debut)} au {format_date(cotisationData.date_fin)}
                        </div>
                        <div>Nombre de cotisants : {cotisationData.membres?.length || 0}</div>
                    </div>
                    {canModify && (
                        <div className="ms-auto d-flex align-items-center gap-2 flex-shrink-0 ps-3">
                            <DropdownEditer
                                list={[
                                    {
                                        can: true,
                                        onClick: () => setShowMembres(!showMembres),
                                        name: showMembres ? "Masquer membres" : "Gérer les membres",
                                    },
                                    {
                                        can: true,
                                        onClick: () => exporterMembresCotisation(association_id, id),
                                        name: "Exporter CSV",
                                    },
                                    { can: true, onClick: () => setIsModifying(true), name: "Modifier" },
                                    "divider",
                                    {
                                        can: true,
                                        onClick: () => {
                                            if (
                                                window.confirm("Êtes-vous sûr de vouloir supprimer cette cotisation ?")
                                            ) {
                                                deleteMutation.mutate();
                                            }
                                        },
                                        name: "Supprimer",
                                    },
                                ]}
                            />
                        </div>
                    )}
                </div>

                {showMembres && canModify && (
                    <div className="mt-3">
                        <h6>Ajouter un cotisant</h6>
                        <div className="mb-3">
                            <Autocomplete
                                placeholder="Rechercher un utilisateur..."
                                onSelect={(user) => addMemberMutation.mutate(user.id)}
                                filter={(u) => !cotisationData.membres.map((u) => u.id).includes(u.id)}
                            />
                        </div>

                        {/* List of current members */}
                        <h6>Cotisants</h6>
                        {cotisationData.membres?.length === 0 ? (
                            <p className="text-muted small">Aucun membre pour cette cotisation</p>
                        ) : (
                            <div style={{ maxHeight: "250px", overflowY: "auto" }}>
                                <ListGroup variant="flush">
                                    {cotisationData.membres.map(({ id }) => (
                                        <Cotisant
                                            key={id}
                                            userId={id}
                                            onRemove={() => removeMemberMutation.mutate(id)}
                                        />
                                    ))}
                                </ListGroup>
                            </div>
                        )}
                    </div>
                )}
            </Card.Body>
        </Card>
    );
}

export default function AssoCotisations({ asso_id, membreData }) {
    const { userData } = useProtected();
    const [isCreating, setIsCreating] = useState(false);

    const { data: cotisations = [], isLoading } = useQuery({
        queryKey: ["cotisations_asso", asso_id],
        queryFn: () => obtenirCotisationsAsso(asso_id),
    });

    const canModify = userData.is_superuser || membreData.autorise;

    return (
        <OngletTemplate
            titre="Gestion des Cotisations"
            isLoading={isLoading}
            avecDropdown={canModify && !isCreating}
            contenuDropdown={[{ can: true, onClick: () => setIsCreating(true), name: "Créer une cotisation" }]}
        >
            {isCreating && (
                <CotisationCard
                    isNew={true}
                    association_id={asso_id}
                    canModify={canModify}
                    stopCreating={() => setIsCreating(false)}
                />
            )}

            {cotisations.length === 0 ? (
                <div className="text-muted text-center py-4">
                    Aucune cotisation n&apos;est définie pour cette association.
                </div>
            ) : (
                cotisations.map((cot) => (
                    <CotisationCard
                        key={cot.id}
                        id={cot.id}
                        association_id={asso_id}
                        canModify={canModify}
                        cotisationData={cot}
                    />
                ))
            )}
        </OngletTemplate>
    );
}
