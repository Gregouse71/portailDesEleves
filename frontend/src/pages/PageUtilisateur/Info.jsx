import { useMemo, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import Select from "react-select";
import { Link } from "react-router-dom";
import {
    chargerUtilisateurs,
    modifierInfos,
    obtenirDataUser,
    selectionnerFillots,
    changerCo,
    selectionnerMarrains,
} from "../../api/api_utilisateurs";
import { Row, Col, Button, Form, InputGroup } from "react-bootstrap";
import { verifierPermission } from "../../api/api_global";
import { useProtected } from "../../Protected";
import OngletTemplate from "../../components/templates/OngletTemplate";
import Chargement from "../../components/elements/Chargement";
import Autocomplete from "../../components/elements/Autocompletion";

export default function TabInfo({ id, autoriseAModifier }) {
    const { userData } = useProtected();
    const queryClient = useQueryClient();
    const [isGestion, setIsGestion] = useState(false);
    const [isGestionLignee, setIsGestionLignee] = useState(false);

    const { data: donneesUtilisateur, isPending: isPendingUser } = useQuery({
        queryKey: ["donneesUtilisateur", id],
        queryFn: () => obtenirDataUser(id),
    });
    const { data: vpp } = useQuery({
        queryKey: ["vpp"],
        queryFn: () => verifierPermission({}, "vpp", userData.id),
    });

    const [selectedP, setSelectedP] = useState();
    const [selectedC, setSelectedC] = useState();
    const [selectedF, setSelectedF] = useState();
    const [instruments, setInstruments] = useState(donneesUtilisateur?.instruments);
    const [langues, setLangues] = useState(donneesUtilisateur?.langues);

    const [userInfos, setUserInfos] = useState(donneesUtilisateur);

    const { data: allUsers = [] } = useQuery({
        queryKey: ["allUsers"],
        queryFn: () => chargerUtilisateurs(),
        enabled: isGestion,
    });
    const options = useMemo(() => {
        return allUsers.map((u) => ({ value: u.id, label: u.nom + " " + u.prenom }));
    }, [allUsers]);

    const copyToClipboard = (text) => {
        if (navigator.clipboard) {
            navigator.clipboard
                .writeText(text)
                .then(() => {})
                .catch((err) => {
                    console.error("Erreur lors de la copie : ", err);
                });
        } else {
            console.err("La fonctionnalité de copier dans le presse-papiers n'est pas supportée.");
        }
    };

    const mutation = useMutation({
        mutationFn: async (updatedInfos) => {
            const { marrain, ...otherInfos } = updatedInfos;
            await modifierInfos(id, { ...otherInfos, instruments, langues });

            const newCoIds = selectedC.map((c) => c.value);
            await changerCo(id, newCoIds);
        },
        onSuccess: () => {
            setIsGestion(false);
        },
        onSettled: () => {
            queryClient.invalidateQueries(["donneesUtilisateur", id]);
        },
    });

    const mutationLignee = useMutation({
        mutationFn: async () => {
            await selectionnerMarrains(
                id,
                selectedP.map((f) => f.value),
            );
            await selectionnerFillots(
                id,
                selectedF.map((f) => f.value),
            );
        },
        onSuccess: () => {
            setIsGestionLignee(false);
        },
        onSettled: () => {
            queryClient.invalidateQueries(["donneesUtilisateur", id]);
        },
    });

    const handleChange = (e) => {
        const { name, value } = e.target;
        setUserInfos({ ...userInfos, [name]: value });
    };

    const handleInstruChange = (index, field, value) => {
        const newInstruments = [...instruments];
        newInstruments[index] = { ...newInstruments[index], [field]: value };
        setInstruments(newInstruments);
    };

    const ajouterInstru = () => {
        setInstruments([...instruments, { name: "", niveau: "" }]);
    };

    const supprimerInstru = (index) => {
        setInstruments(instruments.filter((_, i) => i !== index));
    };

    const handleLangueChange = (index, field, value) => {
        const newLangues = [...langues];
        newLangues[index] = { ...newLangues[index], [field]: value };
        setLangues(newLangues);
    };

    const ajouterLangue = () => {
        setLangues([...langues, { name: "", niveau: "" }]);
    };

    const supprimerLangue = (index) => {
        setLangues(langues.filter((_, i) => i !== index));
    };

    const handleCancel = () => {
        setUserInfos(donneesUtilisateur);
        setInstruments(donneesUtilisateur.instruments || []);
        setLangues(donneesUtilisateur.langues || []);
        setSelectedC(donneesUtilisateur.cos?.map((c) => ({ value: c.id, label: c.nom_utilisateur })) || []);
        setIsGestion(false);
    };

    const toggleGestion = () => {
        if (isGestion) {
            handleCancel();
        } else {
            setSelectedC(donneesUtilisateur?.cos.map((c) => ({ value: c.id, label: c.nom_utilisateur })));
            setUserInfos(donneesUtilisateur);
            setInstruments(donneesUtilisateur?.instruments);
            setLangues(donneesUtilisateur?.langues);
            setIsGestion(true);
        }
    };

    const handleCancelLignee = () => {
        setSelectedP(donneesUtilisateur?.marrains.map((f) => ({ value: f.id, label: f.nom_utilisateur })));
        setSelectedF(donneesUtilisateur.fillots?.map((f) => ({ value: f.id, label: f.nom_utilisateur })) || []);
        setIsGestionLignee(false);
    };

    const toggleGestionLignee = () => {
        if (isGestionLignee) {
            handleCancelLignee();
        } else {
            setSelectedP(donneesUtilisateur?.marrains.map((f) => ({ value: f.id, label: f.nom_utilisateur })));
            setSelectedF(donneesUtilisateur?.fillots.map((f) => ({ value: f.id, label: f.nom_utilisateur })));
            setIsGestionLignee(true);
        }
    };

    const formaterDate = (dateString) => {
        if (!dateString) return "";
        const date = new Date(dateString);
        return date.toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
    };

    const formaterDateForInput = (dateString) => {
        if (!dateString) return "";
        const date = new Date(dateString);
        return date.toISOString().split("T")[0];
    };

    if (isPendingUser || !donneesUtilisateur) {
        return <Chargement />;
    }

    return (
        <OngletTemplate
            titre="Informations"
            avecDropdown={autoriseAModifier}
            contenuDropdown={[
                { can: autoriseAModifier, onClick: toggleGestion, name: "Modifier" },
                { can: vpp, onClick: toggleGestionLignee, name: "Modifier la lignée" },
            ]}
        >
            <Row>
                <Col md={6}>
                    <InputGroup className="mb-3">
                        <InputGroup.Text>
                            <img src="/assets/icons/phone.svg" alt="Phone" style={{ width: "20px" }} />
                        </InputGroup.Text>
                        <Form.Control
                            name="telephone"
                            value={(isGestion ? userInfos?.telephone : donneesUtilisateur.telephone) || ""}
                            placeholder="01 23 45 67 89"
                            disabled={!isGestion}
                            onChange={handleChange}
                        />
                        <Button
                            variant="outline-secondary"
                            onClick={() =>
                                copyToClipboard((isGestion ? userInfos?.telephone : donneesUtilisateur.telephone) || "")
                            }
                        >
                            Copier
                        </Button>
                    </InputGroup>
                </Col>
                <Col md={6}>
                    <InputGroup className="mb-3">
                        <InputGroup.Text>
                            <img src="/assets/icons/mail.svg" alt="Mail" style={{ width: "20px" }} />
                        </InputGroup.Text>
                        <Form.Control
                            name="email"
                            value={(isGestion ? userInfos?.email : donneesUtilisateur.email) || ""}
                            placeholder="example@mail.com"
                            disabled={!isGestion}
                            onChange={handleChange}
                        />
                        <Button
                            variant="outline-secondary"
                            onClick={() =>
                                copyToClipboard((isGestion ? userInfos?.email : donneesUtilisateur.email) || "")
                            }
                        >
                            Copier
                        </Button>
                    </InputGroup>
                </Col>
            </Row>

            {!(isGestion || isGestionLignee) ? (
                <div className="list-question">
                    <div>
                        <b>Promo :</b> {donneesUtilisateur.cycle !== "ic" && donneesUtilisateur.cycle}
                        {donneesUtilisateur.promotion}
                    </div>
                    <div>
                        <b>Date de naissance :</b> {formaterDate(donneesUtilisateur.date_de_naissance)}
                    </div>
                    <div>
                        <b>Ville d&apos;origine :</b> {donneesUtilisateur.ville_origine}
                    </div>
                    <div>
                        <b>Chambre :</b> {donneesUtilisateur.chambre}
                    </div>
                    {donneesUtilisateur.instruments && donneesUtilisateur.instruments.length > 0 && (
                        <div>
                            <b>Instruments :</b>{" "}
                            {donneesUtilisateur.instruments.map((instrument, index) => (
                                <span key={index}>
                                    {instrument.name}
                                    {instrument.niveau ? ` (${instrument.niveau})` : ""}
                                    {index < donneesUtilisateur.instruments.length - 1 ? ", " : ""}
                                </span>
                            ))}
                        </div>
                    )}
                    {donneesUtilisateur.langues && donneesUtilisateur.langues.length > 0 && (
                        <div>
                            <b>Langues :</b>{" "}
                            {donneesUtilisateur.langues.map((langue, index) => (
                                <span key={index}>
                                    {langue.name}
                                    {langue.niveau ? ` (${langue.niveau})` : ""}
                                    {index < donneesUtilisateur.langues.length - 1 ? ", " : ""}
                                </span>
                            ))}
                        </div>
                    )}
                    <div>
                        {donneesUtilisateur.cos && donneesUtilisateur.cos.length > 0 && (
                            <div>
                                <b>Cos :</b>{" "}
                                {donneesUtilisateur.cos.map((co, index) => (
                                    <span key={co.id}>
                                        <Link to={`/utilisateur/${co.id}`}>{co.nom_utilisateur}</Link>
                                        {index < donneesUtilisateur.cos.length - 1 ? ", " : ""}
                                    </span>
                                ))}
                            </div>
                        )}
                        {donneesUtilisateur.marrains && donneesUtilisateur.marrains.length > 0 && (
                            <div>
                                <b>Marrains :</b>{" "}
                                {donneesUtilisateur.marrains.map((marrain, index) => (
                                    <span key={marrain.id}>
                                        <Link to={`/utilisateur/${marrain.id}`}>{marrain.nom_utilisateur}</Link>
                                        {index < donneesUtilisateur.marrains.length - 1 ? ", " : ""}
                                    </span>
                                ))}
                            </div>
                        )}
                        {donneesUtilisateur.fillots && donneesUtilisateur.fillots.length > 0 && (
                            <div>
                                <b>Fillots :</b>{" "}
                                {donneesUtilisateur.fillots.map((fillot, index) => (
                                    <span key={fillot.id}>
                                        <Link to={`/utilisateur/${fillot.id}`}>{fillot.nom_utilisateur}</Link>
                                        {index < donneesUtilisateur.fillots.length - 1 ? ", " : ""}
                                    </span>
                                ))}
                            </div>
                        )}
                    </div>
                </div>
            ) : (
                <Form>
                    {isGestion && (
                        <>
                            <Form.Group as={Row} className="mb-3">
                                <Form.Label column sm="2">
                                    Surnom
                                </Form.Label>
                                <Col sm="10">
                                    <Form.Control
                                        type="text"
                                        name="surnom"
                                        value={userInfos.surnom}
                                        onChange={handleChange}
                                    />
                                </Col>
                            </Form.Group>
                            <Form.Group as={Row} className="mb-3">
                                <Form.Label column sm="2">
                                    Pronoms
                                </Form.Label>
                                <Col sm="10">
                                    <Form.Control
                                        type="text"
                                        name="pronoms"
                                        value={userInfos.pronoms}
                                        onChange={handleChange}
                                    />
                                </Col>
                            </Form.Group>
                            <Form.Group as={Row} className="mb-3">
                                <Form.Label column sm="2">
                                    Promo
                                </Form.Label>
                                <Col sm="10">
                                    <Form.Control value={userInfos.promotion} disabled />
                                </Col>
                            </Form.Group>
                            <Form.Group as={Row} className="mb-3">
                                <Form.Label column sm="2">
                                    Date de naissance
                                </Form.Label>
                                <Col sm="10">
                                    <Form.Control
                                        type="date"
                                        name="date_de_naissance"
                                        value={formaterDateForInput(userInfos.date_de_naissance)}
                                        onChange={handleChange}
                                    />
                                </Col>
                            </Form.Group>
                            <Form.Group as={Row} className="mb-3">
                                <Form.Label column sm="2">
                                    Ville d&apos;origine
                                </Form.Label>
                                <Col sm="10">
                                    <Form.Control
                                        type="text"
                                        name="ville_origine"
                                        value={userInfos.ville_origine}
                                        onChange={handleChange}
                                    />
                                </Col>
                            </Form.Group>
                            <Form.Group as={Row} className="mb-3">
                                <Form.Label column sm="2">
                                    Chambre
                                </Form.Label>
                                <Col sm="10">
                                    <Form.Control
                                        type="text"
                                        name="chambre"
                                        value={userInfos.chambre}
                                        onChange={handleChange}
                                    />
                                </Col>
                            </Form.Group>

                            <Form.Group as={Row} className="mb-3">
                                <Form.Label column sm="2">
                                    Instruments
                                </Form.Label>
                                <Col sm="10">
                                    {instruments &&
                                        instruments.map((elt, ind) => (
                                            <Row key={ind} className="mb-2 align-items-center">
                                                <Col>
                                                    <Form.Control
                                                        value={elt.name}
                                                        onChange={(e) =>
                                                            handleInstruChange(ind, "name", e.target.value)
                                                        }
                                                        placeholder="Instrument"
                                                    />
                                                </Col>
                                                <Col>
                                                    <Form.Control
                                                        value={elt.niveau}
                                                        onChange={(e) =>
                                                            handleInstruChange(ind, "niveau", e.target.value)
                                                        }
                                                        placeholder="Niveau (ex: Débutant)"
                                                    />
                                                </Col>
                                                <Col xs="auto">
                                                    <Button variant="danger" onClick={() => supprimerInstru(ind)}>
                                                        <img src="/assets/icons/delete.svg" alt="Supprimer" />
                                                    </Button>
                                                </Col>
                                            </Row>
                                        ))}
                                    <Button variant="outline-primary" size="sm" onClick={ajouterInstru}>
                                        Ajouter instrument
                                    </Button>
                                </Col>
                            </Form.Group>
                            <Form.Group as={Row} className="mb-3">
                                <Form.Label column sm="2">
                                    Langues
                                </Form.Label>
                                <Col sm="10">
                                    {langues &&
                                        langues.map((elt, ind) => (
                                            <Row key={ind} className="mb-2 align-items-center">
                                                <Col>
                                                    <Form.Control
                                                        value={elt.name}
                                                        onChange={(e) =>
                                                            handleLangueChange(ind, "name", e.target.value)
                                                        }
                                                        placeholder="Langue"
                                                    />
                                                </Col>
                                                <Col>
                                                    <Form.Control
                                                        value={elt.niveau}
                                                        onChange={(e) =>
                                                            handleLangueChange(ind, "niveau", e.target.value)
                                                        }
                                                        placeholder="Niveau (ex: Débutant)"
                                                    />
                                                </Col>
                                                <Col xs="auto">
                                                    <Button variant="danger" onClick={() => supprimerLangue(ind)}>
                                                        <img src="/assets/icons/delete.svg" alt="Supprimer" />
                                                    </Button>
                                                </Col>
                                            </Row>
                                        ))}
                                    <Button variant="outline-primary" size="sm" onClick={ajouterLangue}>
                                        Ajouter langue
                                    </Button>
                                </Col>
                            </Form.Group>
                            <Form.Group as={Row} className="mb-3">
                                <Form.Label column sm="2">
                                    Co
                                </Form.Label>
                                <Col sm="10">
                                    <Select
                                        isMulti
                                        options={options}
                                        value={selectedC}
                                        onChange={setSelectedC}
                                        isClearable
                                        classNamePrefix="react-select"
                                    />
                                </Col>
                            </Form.Group>
                        </>
                    )}
                    {isGestionLignee && (
                        <>
                            <Form.Group as={Row} className="mb-3">
                                <Form.Label column sm="2">
                                    Marrain
                                </Form.Label>
                                <Col sm="10">
                                    {selectedP &&
                                        selectedP.map((elt, ind) => (
                                            <Row key={ind} className="mb-2 align-items-center">
                                                <Col>{elt.label}</Col>
                                                <Col xs="auto">
                                                    <Button
                                                        variant="danger"
                                                        onClick={() =>
                                                            setSelectedP(selectedP.filter((_, i) => i !== ind))
                                                        }
                                                    >
                                                        <img src="/assets/icons/delete.svg" alt="Supprimer" />
                                                    </Button>
                                                </Col>
                                            </Row>
                                        ))}
                                    <Autocomplete
                                        placeholder="Ajouter un marrain..."
                                        onSelect={(u) =>
                                            setSelectedP([...selectedP, { value: u.id, label: u.nom + " " + u.prenom }])
                                        }
                                    />
                                </Col>
                            </Form.Group>
                            <Form.Group as={Row} className="mb-3">
                                <Form.Label column sm="2">
                                    Fillots
                                </Form.Label>
                                <Col sm="10">
                                    {selectedF &&
                                        selectedF.map((elt, ind) => (
                                            <Row key={ind} className="mb-2 align-items-center">
                                                <Col>{elt.label}</Col>
                                                <Col xs="auto">
                                                    <Button
                                                        variant="danger"
                                                        onClick={() =>
                                                            setSelectedF(selectedF.filter((_, i) => i !== ind))
                                                        }
                                                    >
                                                        <img src="/assets/icons/delete.svg" alt="Supprimer" />
                                                    </Button>
                                                </Col>
                                            </Row>
                                        ))}
                                    <Autocomplete
                                        placeholder="Ajouter un fillot..."
                                        onSelect={(u) =>
                                            setSelectedF([...selectedF, { value: u.id, label: u.nom + " " + u.prenom }])
                                        }
                                    />
                                </Col>
                            </Form.Group>
                        </>
                    )}

                    <div className="d-flex gap-2 mt-3">
                        <Button
                            variant="success"
                            onClick={() => {
                                isGestion && mutation.mutate(userInfos);
                                isGestionLignee && mutationLignee.mutate();
                            }}
                        >
                            Valider
                        </Button>
                        <Button
                            variant="danger"
                            onClick={() => {
                                isGestion && handleCancel();
                                isGestionLignee && handleCancelLignee();
                            }}
                        >
                            Annuler
                        </Button>
                    </div>
                </Form>
            )}
        </OngletTemplate>
    );
}
