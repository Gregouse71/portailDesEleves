import { useNavigate } from "react-router-dom";
import { seDeconnecter, verifierPermission } from "../../api/api_global";
import { useState, useRef } from "react";
import { Container, Navbar, Nav, NavDropdown, Form, FormControl } from "react-bootstrap";
import "../../assets/styles/header.scss";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import ThemeSwitcher from "../elements/ThemeSwitcher";
import { useProtected } from "../../Protected";
import { useLayout } from "../../layouts/Layout";
import Mines from "../../assets/icons/mines.svg?react";
import ChampAvecCroix from "../elements/ChampAvecCroix";
import { listerCles } from "../../api/api_cles";

const Dropdown = ({ title, list, end, setExpanded }) => {
    const navigate = useNavigate();
    const [show, setShow] = useState(false);
    const timeout = useRef(null);
    const handleMouseEnter = () => {
        if (timeout.current) clearTimeout(timeout.current);
        setShow(true);
    };

    const handleMouseLeave = () => {
        timeout.current = setTimeout(() => {
            setShow(false);
        }, 50);
    };

    return (
        <>
            {/* Visible uniquement sur PC */}
            <NavDropdown
                align={end ? "end" : "start"}
                title={title}
                id="basic-nav-dropdown"
                className="d-none d-md-block"
                show={show}
                onMouseEnter={handleMouseEnter}
                onMouseLeave={handleMouseLeave}
            >
                {list.map((elt, i) => {
                    const [type, target, title] = elt;
                    switch (type) {
                        case "divider":
                            return <NavDropdown.Divider key={i} />;
                        case "navigate":
                            return (
                                <NavDropdown.Item
                                    key={i}
                                    onClick={() => {
                                        navigate(target);
                                        setExpanded(false);
                                    }}
                                >
                                    {title}
                                </NavDropdown.Item>
                            );
                        case "link":
                            return (
                                <NavDropdown.Item key={i} href={target} target="_blank" rel="noopener noreferrer">
                                    {title}
                                </NavDropdown.Item>
                            );
                        case "onClick":
                            return (
                                <NavDropdown.Item key={i} onClick={target}>
                                    {title}
                                </NavDropdown.Item>
                            );
                        case "custom":
                            return target;
                        default:
                            return <></>;
                    }
                })}
            </NavDropdown>

            {/* Expanded Menu for mobile */}
            <div className="mobile-dropdown d-md-none d-flex flex-column">
                {list.map((elt, i) => {
                    const [type, target, title] = elt;
                    switch (type) {
                        case "divider":
                            return <hr key={i} className="my-2 text-muted" />;
                        case "navigate":
                            return (
                                <Nav.Link
                                    key={i}
                                    onClick={() => {
                                        navigate(target);
                                        setExpanded(false);
                                    }}
                                >
                                    {title}
                                </Nav.Link>
                            );
                        case "link":
                            return (
                                <Nav.Link key={i} href={target} target="_blank" rel="noopener noreferrer">
                                    {title}
                                </Nav.Link>
                            );
                        case "onClick":
                            return (
                                <Nav.Link key={i} onClick={target}>
                                    {title}
                                </Nav.Link>
                            );
                        case "custom":
                            return target;
                        default:
                            return <></>;
                    }
                })}
            </div>
        </>
    );
};

export default function Header() {
    const [expanded, setExpanded] = useState(false); // State to control Navbar collapse

    const { userData } = useProtected();
    const { theme, setTheme } = useLayout();
    const navigate = useNavigate();
    const queryClient = useQueryClient();
    const [searchQuery, setSearchQuery] = useState("");

    const { data: octoPermission = false } = useQuery({
        queryKey: ["permOcto"],
        queryFn: () => verifierPermission({}, "octo", userData.id),
    });
    const { data: bieroPermission = false } = useQuery({
        queryKey: ["permBiero"],
        queryFn: () => verifierPermission({}, "biero", userData.id),
    });
    const { data: octoAdminPermission = false } = useQuery({
        queryKey: ["permAdminOcto"],
        queryFn: () => verifierPermission({}, "admin_octo", userData.id),
    });
    const { data: bieroAdminPermission = false } = useQuery({
        queryKey: ["permAdminBiero"],
        queryFn: () => verifierPermission({}, "admin_biero", userData.id),
    });
    const { data: { eligible_api } = { eligible_api: false } } = useQuery({
        queryKey: ["cles"],
        queryFn: () => listerCles({}),
    });

    const handleSearchSubmit = (e) => {
        setExpanded(false);
        e.preventDefault();
        if (searchQuery.length > 0) {
            navigate(`/search?q=${searchQuery}`);
        }
    };

    async function handleLogout() {
        await seDeconnecter();
        navigate("/login"); // Rediriger après déconnexion
        queryClient.invalidateQueries(["id"]);
        setExpanded(false); // Collapse the menu
    }

    const toggleTheme = () => {
        setTheme(theme === "light" ? "dark" : "light");
    };

    return (
        <Navbar
            expand="md"
            sticky="top"
            expanded={expanded}
            onToggle={() => setExpanded(!expanded)}
            className="global-header-header navbar-dark"
        >
            <Container fluid>
                <Navbar.Brand
                    style={{ cursor: "pointer" }}
                    onClick={() => {
                        navigate("/");
                        setExpanded(false);
                    }}
                >
                    Le portail des élèves <Mines className="" style={{ width: "2.5rem", height: "1.5rem" }} />
                </Navbar.Brand>
                <Navbar.Toggle aria-controls="basic-navbar-nav" />
                <Navbar.Collapse id="basic-navbar-nav">
                    <Nav className="w-100 d-flex flex-column flex-md-row align-items-md-center gap-2">
                        <Dropdown
                            title="Services"
                            setExpanded={setExpanded}
                            list={[
                                ["navigate", "/", "Accueil"],
                                ["navigate", "/assos", "Associations"],
                                ["navigate", "/assos/planning", "Planning associatif"],
                                ["navigate", "/trombi", "Trombinoscope"],
                                ["navigate", "/publications", "Publications récentes"],
                                ["navigate", "/vendomes", "Vendômes"],
                                ["navigate", "/palums", "Palums"],
                                ...(octoPermission || octoAdminPermission || bieroPermission || bieroAdminPermission
                                    ? [["divider"], ["navigate", "/soifguard", "Soifguard"]]
                                    : []),
                            ]}
                        />
                        <Dropdown
                            title="Jeux"
                            setExpanded={setExpanded}
                            list={[
                                ["navigate", "/jeux/2048", "2048"],
                                ["navigate", "/jeux/echecs", "Échecs"],
                            ]}
                        />
                        <Dropdown
                            title="Liens externes"
                            setExpanded={setExpanded}
                            list={[
                                // On va essayer de pas spoil les 1A avec nos histoire de baptême
                                // ["link", "https://discord.gg/3MtV8cgTRu/", "Serveur Discord de dev"],
                                ["link", "https://oasis.minesparis.psl.eu/", "Oasis"],
                                ["link", "https://moodle.psl.eu/", "Moodle"],
                                [
                                    "link",
                                    "https://docs.google.com/spreadsheets/d/142xvjhkUjzzgCQSgEiFV6B-18io82bMogjxYIbHKGF8/edit",
                                    "Sheet des stages",
                                ],
                                [
                                    "link",
                                    "https://eleves.rezal-mdm.com/upload/associations/bde/Procédure de réservation des véhicules des Mines-e2e3d411-5eca-49a0-92f6-9fe14648c115.pdf",
                                    "Réservation véhicule des Mines",
                                ],
                                ["link", "https://mines-paris.org/", "Portail des Alumni"],
                            ]}
                        />

                        <div className="d-none d-md-block flex-grow-1"></div>

                        <Form className="d-flex form-navbar" onSubmit={handleSearchSubmit}>
                            <ChampAvecCroix valeur={searchQuery} onClear={() => setSearchQuery("")}>
                                <FormControl
                                    type="search"
                                    placeholder="Trouver un utilisateur"
                                    aria-label="Search"
                                    className="rounded-end py-1"
                                    value={searchQuery}
                                    onChange={(e) => setSearchQuery(e.target.value)}
                                />
                            </ChampAvecCroix>
                        </Form>

                        <Dropdown
                            title={userData ? userData.nom_utilisateur : "Connexion..."}
                            end={true}
                            setExpanded={setExpanded}
                            list={[
                                ["navigate", `/utilisateur/${userData.id}`, "Ma page"],
                                ...(eligible_api ? [["navigate", "/apidocs", "Clés d'API"]] : []),
                                ...(userData.is_superuser ? [["navigate", "/administration", "Administration"]] : []),
                                ["onClick", handleLogout, "Déconnexion"],
                                ["divider"],
                                [
                                    "custom",
                                    <div key="key" className="d-flex justify-content-between align-items-center px-3">
                                        Thème
                                        <ThemeSwitcher theme={theme} toggleTheme={toggleTheme} />
                                    </div>,
                                ],
                            ]}
                        />
                    </Nav>
                </Navbar.Collapse>
            </Container>
        </Navbar>
    );
}
