// App.jsx
// Gere les routes principales

import { Routes, Route, Navigate } from "react-router-dom";
import { useState, useEffect, lazy, Suspense } from "react";
import { Spinner } from "react-bootstrap";
import { ProtectedRoute } from "./Protected";
import { Layout, LayoutProvider } from "./layouts/Layout";
import MatrixRain from "./components/MatrixRain";
import Notifications from "./components/elements/Notifications";

// Lazy imports
const PublicationsRecentes = lazy(() => import("./pages/Home/PublicationsRecentes"));
const Soifguard = lazy(() => import("./pages/Soifguard/Soifguard"));
const Admin = lazy(() => import("./pages/Admin/Admin"));
const ListeAssos = lazy(() => import("./pages/PageAsso/AssoListe"));
const Home = lazy(() => import("./pages/Home/Home"));
const Asso = lazy(() => import("./pages/PageAsso/PageAsso"));
const Trombi = lazy(() => import("./pages/Trombi/Trombi"));
const TrombiPromo = lazy(() => import("./pages/Trombi/TrombiPromo"));
const PlanningAsso = lazy(() => import("./pages/Home/PlanningAsso"));
const ProposerSondage = lazy(() => import("./pages/Sondage/ProposerSondage"));
const HistoriqueSondages = lazy(() => import("./pages/Sondage/HistoriqueSondages"));
const GererSondages = lazy(() => import("./pages/Sondage/GererSondages"));
const PageUtilisateur = lazy(() => import("./pages/PageUtilisateur/PageUtilisateur"));
const AjouterAssociation = lazy(() => import("./pages/PageAsso/AssoAjouter"));
const FormulaireConnexion = lazy(() => import("./pages/Auth/FormulaireConnexion"));
const Search = lazy(() => import("./pages/Home/Search"));
const ClassementSondage = lazy(() => import("./pages/Sondage/ClassementSondage"));
const Vendomes = lazy(() => import("./pages/Home/Vendomes"));
const Palums = lazy(() => import("./pages/Home/Palums"));
const NouveauMDP = lazy(() => import("./pages/Auth/NouveauMDP"));
const MDPoublie = lazy(() => import("./pages/Auth/MDPoublie"));
const Jeux2048 = lazy(() => import("./pages/Jeux/2048"));
const EchecsLobby = lazy(() => import("./pages/Jeux/Echecs/EchecsLobby"));
const EchecsStats = lazy(() => import("./pages/Jeux/Echecs/EchecsStats"));
const EchecsPartie = lazy(() => import("./pages/Jeux/Echecs/EchecsPartie"));
const CleApi = lazy(() => import("./pages/CleApi/CleApi"));
const PublicLayout = lazy(() => import("./layouts/PublicLayout"));
const PublicAccueil = lazy(() => import("./pages/Public/PublicAccueil"));
const PublicAdmissibles = lazy(() => import("./pages/Public/PublicLaVie"));
const PublicEntreprises = lazy(() => import("./pages/Public/PublicEntreprises"));
const PublicCours = lazy(() => import("./pages/Public/PublicCours"));

export default function App() {
    const [theme, setTheme] = useState(() => {
        // Matrix theme start and end dates
        const matrixStart = new Date("2026-11-30T00:00:00");
        const matrixEnd = new Date("2026-12-08T11:59:59");
        const now = new Date();

        if (now >= matrixStart && now <= matrixEnd) {
            return "matrix";
        }

        const storedTheme = localStorage.getItem("theme");
        if (storedTheme === "light" || storedTheme === "dark") {
            return storedTheme;
        }
        // If no theme is stored, check for system preference
        const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
        return prefersDark ? "dark" : "light";
    });

    useEffect(() => {
        document.body.setAttribute("data-theme", theme);
        if (theme !== "matrix") {
            localStorage.setItem("theme", theme);
        }
    }, [theme]);

    // Pas de rebond quand on arrive en haut de la page, mais rafraichissement
    // sur mobile quand le scroll commence en haut
    useEffect(() => {
        const handleTouchStart = () => {
            const atTop = window.scrollY <= 0;
            document.documentElement.style.overscrollBehaviorY = atTop ? "auto" : "none";
            document.body.style.overscrollBehaviorY = atTop ? "auto" : "none";
        };

        window.addEventListener("touchstart", handleTouchStart, { passive: true });
        return () => window.removeEventListener("touchstart", handleTouchStart);
    }, []);

    return (
        <>
            {theme === "matrix" && <MatrixRain />}
            <LayoutProvider theme={theme} setTheme={setTheme}>
                <Suspense
                    fallback={
                        <div className="d-flex justify-content-center mt-5">
                            <Spinner animation="border" variant="primary" />
                        </div>
                    }
                >
                    <Routes>
                        <Route path="/login" element={<FormulaireConnexion />} />
                        <Route path="/reset/:token" element={<NouveauMDP />} />
                        <Route path="/oublie" element={<MDPoublie />} />
                        <Route path="/public" element={<PublicLayout />}>
                            <Route index element={<PublicAccueil />} />
                            <Route path="lavie" element={<PublicAdmissibles />} />
                            <Route path="entreprises" element={<PublicEntreprises />} />
                            <Route path="cours" element={<PublicCours />} />
                        </Route>
                        <Route path="/" element={<ProtectedRoute />}>
                            <Route element={<Layout />}>
                                <Route index element={<Home />} />
                                <Route path="assos">
                                    <Route index element={<ListeAssos />} />
                                    <Route path="get/:id/*" element={<Asso />} />
                                    <Route path="planning" element={<PlanningAsso />} />
                                    <Route path="ajouter" element={<AjouterAssociation />} />
                                </Route>
                                <Route path="trombi">
                                    <Route index path="*" element={<Trombi />} />
                                    <Route path="get/:promo" element={<TrombiPromo />} />
                                </Route>
                                <Route path="sondage">
                                    <Route path="classement" element={<ClassementSondage />} />
                                    <Route path="proposer" element={<ProposerSondage />} />
                                    <Route path="gerer" element={<GererSondages />} />
                                    <Route path="historique" element={<HistoriqueSondages />} />
                                </Route>
                                <Route path="utilisateur">
                                    <Route path=":id/*" element={<PageUtilisateur />} />
                                </Route>
                                <Route path="jeux/*">
                                    <Route path="2048" element={<Jeux2048 />} />
                                    <Route path="echecs" element={<EchecsLobby />} />
                                    <Route path="echecs/stats/:utilisateurId" element={<EchecsStats />} />
                                    <Route path="echecs/partie/:partieId" element={<EchecsPartie />} />
                                </Route>
                                <Route path="search" element={<Search />} />
                                <Route path="vendomes" element={<Vendomes />} />
                                <Route path="palums" element={<Palums />} />
                                <Route path="publications" element={<PublicationsRecentes />} />
                                <Route path="apidocs" element={<CleApi />} />
                            </Route>
                            <Route path="soifguard/*" element={<Soifguard />}></Route>
                            <Route path="/administration" element={<Admin />} />
                        </Route>
                        <Route path="*" element={<Navigate to="/" />} />
                    </Routes>
                </Suspense>
            </LayoutProvider>
            <Notifications />
        </>
    );
}
