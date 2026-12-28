import { useEffect, useRef, useState } from "react";
import { Alert, Button, Card, Col, Form, ProgressBar, Row } from "react-bootstrap";
import { Trash } from "react-bootstrap-icons";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { associerPhotos, envoyerPhotoProfil } from "../../api/api_utilisateurs";
import Autocomplete, { libelleUtilisateur } from "../../components/elements/Autocompletion";

const PHOTO_PAR_DEFAUT = "utilisateurs/Logo.png";

const memeFichier = (a, b) => a.name === b.name && a.size === b.size && a.lastModified === b.lastModified;

function Miniature({ photo }) {
    const image = useRef(null);

    useEffect(() => {
        const url = URL.createObjectURL(photo);
        image.current.src = url;
        return () => URL.revokeObjectURL(url);
    }, [photo]);

    return (
        <img
            ref={image}
            alt={photo.name}
            width={96}
            height={96}
            loading="lazy"
            decoding="async"
            className="rounded object-fit-cover flex-shrink-0"
        />
    );
}

function CartePhoto({ ligne, enDouble, desactive, onAssocier, onRetirer }) {
    const { photo, utilisateur, probleme, echec } = ligne;

    return (
        <Card className="h-100">
            <Card.Body className="d-flex gap-3 p-2">
                <Miniature photo={photo} />
                <div className="flex-grow-1" style={{ minWidth: 0 }}>
                    <div className="small text-muted text-truncate" title={photo.name}>
                        {photo.name}
                    </div>
                    {utilisateur ? (
                        <>
                            <strong className="text-break">{libelleUtilisateur(utilisateur)}</strong>
                            {utilisateur.photo !== PHOTO_PAR_DEFAUT && (
                                <div className="small text-warning-emphasis">Remplacera sa photo actuelle</div>
                            )}
                            {enDouble && <div className="small text-danger">Plusieurs photos pour cet élève</div>}
                            {echec && <div className="small text-danger">Échec : {echec}</div>}
                        </>
                    ) : (
                        <>
                            <div className="small text-warning-emphasis mb-1">{probleme}</div>
                            <Autocomplete placeholder="Rechercher un élève..." onSelect={onAssocier} />
                        </>
                    )}
                    <div className="mt-2 d-flex gap-2">
                        {utilisateur && (
                            <Button
                                size="sm"
                                variant="outline-secondary"
                                disabled={desactive}
                                onClick={() => onAssocier(null)}
                            >
                                Changer d&apos;élève
                            </Button>
                        )}
                        <Button
                            size="sm"
                            variant="outline-danger"
                            disabled={desactive}
                            onClick={onRetirer}
                            title="Retirer cette photo"
                            aria-label={`Retirer ${photo.name}`}
                        >
                            <Trash />
                        </Button>
                    </div>
                </div>
            </Card.Body>
        </Card>
    );
}

export default function PhotosManager() {
    const queryClient = useQueryClient();
    const [lignes, setLignes] = useState([]);
    const [progression, setProgression] = useState(null);
    const [bilan, setBilan] = useState(null);
    const prochainId = useRef(0);

    const modifierLigne = (id, changements) =>
        setLignes((liste) => liste.map((ligne) => (ligne.id === id ? { ...ligne, ...changements } : ligne)));
    const retirerLigne = (id) => setLignes((liste) => liste.filter((ligne) => ligne.id !== id));

    const ajoutMutation = useMutation({
        mutationFn: (photos) => associerPhotos({ noms: photos.map(({ name }) => name) }),
        onSuccess: (associations, photos) => {
            if (!associations) return;
            const nouvelles = photos.map((photo, i) => ({ id: prochainId.current++, photo, ...associations[i] }));
            setLignes((liste) => [...liste, ...nouvelles]);
        },
    });

    const handlePhotosChange = (e) => {
        const nouvelles = [...e.target.files].filter(
            (photo) => !lignes.some((ligne) => memeFichier(ligne.photo, photo)),
        );
        e.target.value = "";
        setBilan(null);
        if (nouvelles.length > 0) ajoutMutation.mutate(nouvelles);
    };

    const occurrences = {};
    lignes.forEach(({ utilisateur }) => {
        if (utilisateur) occurrences[utilisateur.id] = (occurrences[utilisateur.id] || 0) + 1;
    });
    const estEnDouble = ({ utilisateur }) => !!utilisateur && occurrences[utilisateur.id] > 1;
    const pretes = lignes.filter((ligne) => ligne.utilisateur && !estEnDouble(ligne));
    const aAssocier = lignes.filter((ligne) => !ligne.utilisateur || estEnDouble(ligne));
    const enCours = progression !== null;

    const envoyer = async () => {
        setBilan(null);
        let echecs = 0;
        for (const [i, { id, photo, utilisateur }] of pretes.entries()) {
            setProgression({ faites: i, total: pretes.length });
            try {
                await envoyerPhotoProfil(utilisateur.id, photo);
                retirerLigne(id);
            } catch (erreur) {
                echecs++;
                modifierLigne(id, { echec: erreur.message });
            }
        }
        setProgression(null);
        setBilan({ envoyees: pretes.length - echecs, echecs });
        queryClient.invalidateQueries();
    };

    const afficherCartes = (liste) => (
        <Row className="g-2 mb-4">
            {liste.map((ligne) => (
                <Col key={ligne.id} xs={12} md={6} xl={4}>
                    <CartePhoto
                        ligne={ligne}
                        enDouble={estEnDouble(ligne)}
                        desactive={enCours}
                        onAssocier={(utilisateur) =>
                            modifierLigne(ligne.id, { utilisateur, probleme: null, echec: null })
                        }
                        onRetirer={() => retirerLigne(ligne.id)}
                    />
                </Col>
            ))}
        </Row>
    );

    return (
        <>
            <p className="text-muted">
                Ajoutez les photos de profil d&apos;élèves qui ont déjà un compte. Chaque photo est associée grâce au
                nom du fichier : NOM_prenom ou nom d&apos;utilisateur. Vous pouvez choisir l&apos;élève à la main pour
                les autres.
            </p>
            <Form.Group controlId="photos-a-associer" className="mb-3">
                <Form.Label>Photos (JPG, PNG ou GIF)</Form.Label>
                <Form.Control
                    type="file"
                    accept=".png,.jpg,.jpeg,.gif"
                    multiple
                    disabled={enCours || ajoutMutation.isPending}
                    onChange={handlePhotosChange}
                />
            </Form.Group>

            {bilan && (
                <Alert variant={bilan.echecs ? "warning" : "success"} onClose={() => setBilan(null)} dismissible>
                    Photos enregistrées : {bilan.envoyees}.
                    {bilan.echecs > 0 && ` Échecs : ${bilan.echecs}, à relancer ci-dessous.`}
                </Alert>
            )}

            {aAssocier.length > 0 && (
                <>
                    <h5>À associer ({aAssocier.length})</h5>
                    {afficherCartes(aAssocier)}
                </>
            )}
            {pretes.length > 0 && (
                <>
                    <div className="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2">
                        <h5 className="mb-0">Prêtes ({pretes.length})</h5>
                        <Button onClick={envoyer} disabled={enCours}>
                            {enCours ? "Envoi..." : "Enregistrer les photos prêtes"}
                        </Button>
                    </div>
                    {enCours && (
                        <ProgressBar
                            className="mb-2"
                            now={progression.faites}
                            max={progression.total}
                            label={`${progression.faites} / ${progression.total}`}
                        />
                    )}
                    {afficherCartes(pretes)}
                </>
            )}
        </>
    );
}
