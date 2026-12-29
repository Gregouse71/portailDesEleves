import { useState } from "react";
import { Button, Form, Table, Row, Col, Card, Alert, InputGroup } from "react-bootstrap";
import {
    PersonPlus,
    CloudUpload,
    FileEarmarkSpreadsheet,
    Person,
    Envelope,
    Mortarboard,
    JournalBookmark,
    CheckCircle,
    ExclamationCircle,
    Trash,
} from "react-bootstrap-icons";
import { ajouterUtilisateur, createBulk, processList } from "../../api/api_utilisateurs";
import { useMutation } from "@tanstack/react-query";

const CHAMPS = [
    { nom: "nom_utilisateur", titre: "Utilisateur", largeur: 150 },
    { nom: "prenom", titre: "Prénom", largeur: 140 },
    { nom: "nom", titre: "Nom", largeur: 140 },
    { nom: "email", titre: "Email", largeur: 270, type: "email" },
    { nom: "promotion", titre: "Promo", largeur: 100 },
    { nom: "cycle", titre: "Cycle", largeur: 130, choix: ["ic", "ast", "vs", "ev", "isup", "de"] },
];

const simplifier = (texte) =>
    texte
        .trim()
        .toLowerCase()
        .normalize("NFKD")
        .replace(/[\u0300-\u036f]/g, "");

function trouverErreurs(utilisateur, occurrences) {
    const erreurs = {};
    CHAMPS.forEach(({ nom }) => {
        if (!utilisateur[nom].trim()) erreurs[nom] = "Obligatoire";
    });

    if (utilisateur.refus) erreurs.nom_utilisateur ??= utilisateur.refus;
    if (utilisateur.pris_par) erreurs.nom_utilisateur ??= `Déjà pris par ${utilisateur.pris_par}`;
    if (occurrences[simplifier(utilisateur.nom_utilisateur)] > 1) {
        erreurs.nom_utilisateur ??= "En double dans la liste";
    }
    if (!/^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]+$/.test(simplifier(utilisateur.email))) {
        erreurs.email ??= "Adresse invalide";
    }
    if (!/^\d{2}$/.test(utilisateur.promotion.trim())) erreurs.promotion ??= "2 chiffres, ex. 25";
    const cycles = CHAMPS.find(({ nom }) => nom === "cycle").choix;
    if (!cycles.includes(utilisateur.cycle)) erreurs.cycle ??= `« ${utilisateur.cycle} » inconnu`;
    return erreurs;
}

function LigneUtilisateur({ utilisateur, erreurs, onModifier, onRetirer }) {
    const handleChange = ({ target: { name, value } }) => {
        onModifier({
            ...utilisateur,
            refus: null,
            [name]: value,
            ...(name === "nom_utilisateur" && { pris_par: null }),
        });
    };

    return (
        <tr>
            {CHAMPS.map(({ nom, titre, type = "text", choix }) => {
                const commun = {
                    size: "sm",
                    name: nom,
                    value: utilisateur[nom],
                    onChange: handleChange,
                    isInvalid: !!erreurs[nom],
                    "aria-label": titre,
                };
                return (
                    <td key={nom}>
                        {choix ? (
                            <Form.Select {...commun} value={choix.includes(utilisateur[nom]) ? utilisateur[nom] : ""}>
                                <option value="" disabled>
                                    —
                                </option>
                                {choix.map((valeur) => (
                                    <option key={valeur} value={valeur}>
                                        {valeur.toUpperCase()}
                                    </option>
                                ))}
                            </Form.Select>
                        ) : (
                            <Form.Control {...commun} type={type} />
                        )}
                        <Form.Control.Feedback type="invalid">{erreurs[nom]}</Form.Control.Feedback>
                    </td>
                );
            })}
            <td>
                <Button
                    size="sm"
                    variant="outline-danger"
                    onClick={onRetirer}
                    title="Retirer de la liste"
                    aria-label={`Retirer ${utilisateur.prenom} ${utilisateur.nom} de la liste`}
                >
                    <Trash />
                </Button>
            </td>
        </tr>
    );
}

function TableauImport({ utilisateurs, setUtilisateurs, onCreer, enCours }) {
    const occurrences = {};
    utilisateurs.forEach((u) => {
        const nom = simplifier(u.nom_utilisateur);
        occurrences[nom] = (occurrences[nom] || 0) + 1;
    });
    const lignes = utilisateurs.map((utilisateur) => ({
        utilisateur,
        erreurs: trouverErreurs(utilisateur, occurrences),
    }));
    const valides = lignes.filter(({ erreurs }) => Object.keys(erreurs).length === 0).map((l) => l.utilisateur);
    const nbACorriger = lignes.length - valides.length;
    const pluriel = valides.length > 1 ? "s" : "";

    return (
        <Card className="shadow-sm">
            <Card.Header className="bg-warning text-dark">
                <h5 className="mb-0">Vérification des utilisateurs importés</h5>
            </Card.Header>
            <Card.Body>
                <Table responsive hover striped bordered className="mb-0">
                    <thead>
                        <tr>
                            {CHAMPS.map(({ nom, titre, largeur }) => (
                                <th key={nom} style={{ width: largeur, minWidth: largeur }}>
                                    {titre}
                                </th>
                            ))}
                            <th style={{ width: 50 }}></th>
                        </tr>
                    </thead>
                    <tbody>
                        {lignes.map(({ utilisateur, erreurs }) => (
                            <LigneUtilisateur
                                key={utilisateur.id}
                                utilisateur={utilisateur}
                                erreurs={erreurs}
                                onModifier={(modifie) =>
                                    setUtilisateurs((liste) => liste.map((u) => (u.id === modifie.id ? modifie : u)))
                                }
                                onRetirer={() =>
                                    setUtilisateurs((liste) => liste.filter((u) => u.id !== utilisateur.id))
                                }
                            />
                        ))}
                    </tbody>
                </Table>
                <div className="mt-3 d-flex flex-wrap justify-content-end align-items-center gap-3">
                    <span className={nbACorriger ? "text-danger" : "text-muted"}>
                        {utilisateurs.length} élève{utilisateurs.length > 1 && "s"}
                        {nbACorriger > 0 && `, ${nbACorriger} à corriger ou à retirer`}
                    </span>
                    <Button variant="primary" onClick={() => onCreer(valides)} disabled={!valides.length || enCours}>
                        {enCours ? "Création..." : `Créer ${valides.length} compte${pluriel}`}
                    </Button>
                </div>
            </Card.Body>
        </Card>
    );
}

export default function UserCreation() {
    // State for CSV Upload
    const [file, setFile] = useState();
    const [verifList, setVerifList] = useState([]);
    const [nbCrees, setNbCrees] = useState(null);

    const processMutation = useMutation({
        mutationFn: async () => {
            const data = { file };
            return await processList(data);
        },
        onSuccess: (list) => {
            setNbCrees(null);
            setVerifList(
                list
                    .sort((a, b) => a.nom_utilisateur.localeCompare(b.nom_utilisateur))
                    .map((utilisateur, id) => ({ ...utilisateur, id })),
            );
        },
    });

    const createMutation = useMutation({
        mutationFn: (list) => createBulk({ list }),
        onSuccess: (bilan) => {
            if (!bilan) return;
            const crees = new Set(bilan.crees.map(({ id }) => id));
            const refus = new Map(bilan.refuses.map(({ id, raison }) => [id, raison]));
            setNbCrees(crees.size);
            setVerifList((liste) =>
                liste
                    .filter(({ id }) => !crees.has(id))
                    .map((u) => (refus.has(u.id) ? { ...u, refus: refus.get(u.id) } : u)),
            );
        },
    });

    // State for Single User Add
    const [ajoutUtilisateurForm, setAjoutUtilisateurForm] = useState({
        nomUtilisateur: "",
        email: "",
        nom: "",
        prenom: "",
        promotion: "",
        cycle: "",
    });
    const [utilisateurPhoto, setUtilisateurPhoto] = useState(null);
    const [errorMessage, setErrorMessage] = useState(null);
    const [successMessage, setSuccessMessage] = useState(null);

    const handleAjoutUtilisateurChange = (e) => {
        setAjoutUtilisateurForm({
            ...ajoutUtilisateurForm,
            [e.target.name]: e.target.value,
        });
    };

    const handleAjoutUtilisateurPhotoChange = (e) => {
        setUtilisateurPhoto(e.target.files[0]);
    };

    const handleAjoutUtilisateurSubmit = async (e) => {
        e.preventDefault();
        setSuccessMessage(null);
        setErrorMessage(null);
        try {
            const res = await ajouterUtilisateur(
                ajoutUtilisateurForm.nomUtilisateur,
                ajoutUtilisateurForm.email,
                ajoutUtilisateurForm.prenom,
                ajoutUtilisateurForm.nom,
                ajoutUtilisateurForm.cycle,
                ajoutUtilisateurForm.promotion,
                utilisateurPhoto,
            );
            if (res.ok) {
                setSuccessMessage("Utilisateur ajouté avec succès !");
                // Reset form
                setAjoutUtilisateurForm({
                    nomUtilisateur: "",
                    email: "",
                    nom: "",
                    prenom: "",
                    promotion: "",
                    cycle: "",
                });
                setUtilisateurPhoto(null);
            } else {
                // Handle non-ok responses if the API doesn't throw
                setErrorMessage("Erreur lors de l'ajout (code " + res.status + ")");
            }
        } catch (err) {
            setErrorMessage(err.message || "Une erreur est survenue.");
        }
    };

    return (
        <Row className="g-4">
            {/* Column 1: Import CSV */}
            <Col md={12} lg={6}>
                <Card className="h-100 shadow-sm">
                    <Card.Header className="bg-primary text-white">
                        <h5 className="mb-0 d-flex align-items-center">
                            <FileEarmarkSpreadsheet className="me-2" /> Import de masse (CSV)
                        </h5>
                    </Card.Header>
                    <Card.Body>
                        <Card.Text className="text-muted">
                            Importez une liste d&apos;utilisateurs via un fichier CSV pour les traiter en lot. Une fois
                            importé, les utilisateurs à créer sont affichées avant d&apos;être modifiés puis validés.
                        </Card.Text>
                        <Card.Text className="text-muted">
                            Colonnes attendues : Promo, Nom, Prenom, Email, Cycle. Une colonne Nom_utilisateur est
                            possible : si elle est absente ou vide, le nom est créé automatiquement (25dupont, a25dupont
                            pour un AST, i25dupont pour un ISUP).
                        </Card.Text>
                        {processMutation.isError && (
                            <Alert variant="danger">
                                <ExclamationCircle className="me-2" /> {processMutation.error.message}
                            </Alert>
                        )}
                        <Form
                            onSubmit={(e) => {
                                e.preventDefault();
                                processMutation.mutate();
                            }}
                        >
                            <Form.Group className="mb-3">
                                <Form.Label>Fichier CSV</Form.Label>
                                <Form.Control type="file" accept=".csv" onChange={(e) => setFile(e.target.files[0])} />
                            </Form.Group>
                            <Button
                                variant="primary"
                                type="submit"
                                disabled={!file || processMutation.isPending}
                                className="w-100"
                            >
                                {processMutation.isPending ? (
                                    "Traitement..."
                                ) : (
                                    <>
                                        <CloudUpload className="me-2" /> Importer et Vérifier
                                    </>
                                )}
                            </Button>
                        </Form>
                    </Card.Body>
                </Card>
            </Col>

            {/* Column 2: Add Single User */}
            <Col md={12} lg={6}>
                <Card className="h-100 shadow-sm">
                    <Card.Header className="bg-success text-white">
                        <h5 className="mb-0 d-flex align-items-center">
                            <PersonPlus className="me-2" /> Ajout manuel d&apos;utilisateur
                        </h5>
                    </Card.Header>
                    <Card.Body>
                        {successMessage && (
                            <Alert variant="success" onClose={() => setSuccessMessage(null)} dismissible>
                                <CheckCircle className="me-2" /> {successMessage}
                            </Alert>
                        )}
                        {errorMessage && (
                            <Alert variant="danger" onClose={() => setErrorMessage(null)} dismissible>
                                <ExclamationCircle className="me-2" /> {errorMessage}
                            </Alert>
                        )}

                        <Form onSubmit={handleAjoutUtilisateurSubmit} encType="multipart/form-data">
                            <Row>
                                <Col md={6}>
                                    <Form.Group className="mb-3">
                                        <Form.Label>Prénom</Form.Label>
                                        <InputGroup>
                                            <InputGroup.Text>
                                                <Person />
                                            </InputGroup.Text>
                                            <Form.Control
                                                type="text"
                                                name="prenom"
                                                value={ajoutUtilisateurForm.prenom}
                                                onChange={handleAjoutUtilisateurChange}
                                                required
                                                placeholder="Prénom"
                                            />
                                        </InputGroup>
                                    </Form.Group>
                                </Col>
                                <Col md={6}>
                                    <Form.Group className="mb-3">
                                        <Form.Label>Nom</Form.Label>
                                        <InputGroup>
                                            <InputGroup.Text>
                                                <Person />
                                            </InputGroup.Text>
                                            <Form.Control
                                                type="text"
                                                name="nom"
                                                value={ajoutUtilisateurForm.nom}
                                                onChange={handleAjoutUtilisateurChange}
                                                required
                                                placeholder="Nom"
                                            />
                                        </InputGroup>
                                    </Form.Group>
                                </Col>
                            </Row>

                            <Form.Group className="mb-3">
                                <Form.Label>Nom d&apos;utilisateur</Form.Label>
                                <InputGroup>
                                    <InputGroup.Text>@</InputGroup.Text>
                                    <Form.Control
                                        type="text"
                                        name="nomUtilisateur"
                                        value={ajoutUtilisateurForm.nomUtilisateur}
                                        onChange={handleAjoutUtilisateurChange}
                                        required
                                        placeholder="login"
                                    />
                                </InputGroup>
                            </Form.Group>

                            <Form.Group className="mb-3">
                                <Form.Label>Email</Form.Label>
                                <InputGroup>
                                    <InputGroup.Text>
                                        <Envelope />
                                    </InputGroup.Text>
                                    <Form.Control
                                        type="email"
                                        name="email"
                                        value={ajoutUtilisateurForm.email}
                                        onChange={handleAjoutUtilisateurChange}
                                        required
                                        placeholder="email@exemple.com"
                                    />
                                </InputGroup>
                            </Form.Group>

                            <Row>
                                <Col md={6}>
                                    <Form.Group className="mb-3">
                                        <Form.Label>Promotion</Form.Label>
                                        <InputGroup>
                                            <InputGroup.Text>
                                                <Mortarboard />
                                            </InputGroup.Text>
                                            <Form.Control
                                                type="text"
                                                name="promotion"
                                                value={ajoutUtilisateurForm.promotion}
                                                onChange={handleAjoutUtilisateurChange}
                                                required
                                                placeholder="Ex: 24"
                                            />
                                        </InputGroup>
                                    </Form.Group>
                                </Col>
                                <Col md={6}>
                                    <Form.Group className="mb-3">
                                        <Form.Label>Cycle</Form.Label>
                                        <InputGroup>
                                            <InputGroup.Text>
                                                <JournalBookmark />
                                            </InputGroup.Text>
                                            <Form.Select
                                                name="cycle"
                                                value={ajoutUtilisateurForm.cycle}
                                                onChange={handleAjoutUtilisateurChange}
                                                required
                                            >
                                                <option value="">Sélectionner un cycle...</option>
                                                <option value="ic">IC</option>
                                                <option value="ast">AST</option>
                                                <option value="vs">VS</option>
                                                <option value="ev">EV</option>
                                                <option value="isup">ISUP</option>
                                                <option value="de">DE</option>
                                            </Form.Select>
                                        </InputGroup>
                                    </Form.Group>
                                </Col>
                            </Row>

                            <Form.Group className="mb-3">
                                <Form.Label>Photo de profil</Form.Label>
                                <Form.Control
                                    type="file"
                                    accept="image/*"
                                    onChange={handleAjoutUtilisateurPhotoChange}
                                    required
                                />
                            </Form.Group>

                            <Button variant="success" type="submit" className="w-100">
                                <PersonPlus className="me-2" /> Ajouter l&apos;utilisateur
                            </Button>
                        </Form>
                    </Card.Body>
                </Card>
            </Col>

            {nbCrees !== null && (
                <Col md={12}>
                    <Alert
                        variant={nbCrees ? "success" : "warning"}
                        className="mb-0"
                        onClose={() => setNbCrees(null)}
                        dismissible
                    >
                        {nbCrees === 0 && "Aucun compte créé."}
                        {nbCrees === 1 && "1 compte créé."}
                        {nbCrees > 1 && `${nbCrees} comptes créés.`}
                        {verifList.length > 0 && " Les élèves encore dans le tableau n'ont pas de compte."}
                    </Alert>
                </Col>
            )}

            {/* Section: Verification Table */}
            {verifList.length > 0 && (
                <Col md={12}>
                    <TableauImport
                        utilisateurs={verifList}
                        setUtilisateurs={setVerifList}
                        onCreer={createMutation.mutate}
                        enCours={createMutation.isPending}
                    />
                </Col>
            )}
        </Row>
    );
}
