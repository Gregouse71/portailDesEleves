import { obtenirAssosUtilisateur, modifierOrdreAssos } from "../../api/api_utilisateurs";
import AssoCard from "../../components/elements/AssoCard";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import OngletTemplate from "../../components/templates/OngletTemplate";
import Chargement from "../../components/elements/Chargement";

// Au doigt, il faut garder l'appui pour attraper une carte : sinon, le geste fait défiler la page
const DUREE_APPUI_LONG = 400; // ms
const TOLERANCE_APPUI = 8; // px

export default function TabAsso({ id, autoriseAModifier }) {
    const { data: assos = { actuel: [], ancien: [] }, isLoading } = useQuery({
        queryKey: ["assosUser", id],
        queryFn: () => obtenirAssosUtilisateur(id),
    });

    if (isLoading) return <Chargement />;
    return (
        <AssosDnd id={id} autoriseAModifier={autoriseAModifier} initActuel={assos.actuel} initAncien={assos.ancien} />
    );
}

function AssosList({ id, autoriseAModifier, list, setList, type }) {
    const [dragState, setDragState] = useState(null); // { from, over }
    const dragIdxRef = useRef(null);
    const grilleRef = useRef(null);
    const appuiRef = useRef(null); // Doigt posé sur une carte : { x, y, from, attrape, minuteur }

    useEffect(() => {
        const grille = grilleRef.current;
        const bloquerDefilement = (e) => {
            if (appuiRef.current?.attrape) e.preventDefault();
        };
        // React écoute touchmove en mode passif, ce qui empêche de bloquer le défilement
        grille.addEventListener("touchmove", bloquerDefilement, { passive: false });
        return () => {
            grille.removeEventListener("touchmove", bloquerDefilement);
            clearTimeout(appuiRef.current?.minuteur);
        };
    }, []);

    const annulerAppui = () => {
        clearTimeout(appuiRef.current?.minuteur);
        appuiRef.current = null;
        setDragState(null);
    };

    const carteSousLeDoigt = (touch) => {
        const carte = document
            .elementFromPoint(touch.clientX, touch.clientY)
            ?.closest(`[data-type="${type}"][data-idx]`);
        return carte ? Number(carte.dataset.idx) : null;
    };

    const reorder = async (from, to) => {
        if (from === null || to === null || from === to) return;
        const next = [...list];
        const [moved] = next.splice(from, 1);
        next.splice(to, 0, moved);
        setList(next);
        await modifierOrdreAssos(
            id,
            next.map((a, i) => ({ id: a.mandat_id, ordre: i })),
        );
    };

    return (
        <div className="cards-grid" ref={grilleRef}>
            {list.map((asso, index) => {
                const isDragging = dragState?.from === index;
                const isOver = dragState?.over === index && dragState?.from !== index;

                return (
                    <div
                        key={asso.mandat_id || `${asso.asso_id}-${index}`}
                        data-idx={index}
                        data-type={type}
                        draggable={autoriseAModifier}
                        onDragStart={(e) => {
                            // Au doigt, le glisser-déposer est géré par les événements touch
                            if (appuiRef.current) e.preventDefault();
                            else dragIdxRef.current = index;
                        }}
                        onDragOver={(e) => e.preventDefault()}
                        onDrop={() => {
                            reorder(dragIdxRef.current, index);
                            dragIdxRef.current = null;
                        }}
                        onContextMenu={(e) => {
                            if (appuiRef.current) e.preventDefault();
                        }}
                        onTouchStart={(e) => {
                            if (!autoriseAModifier) return;
                            annulerAppui();
                            if (e.touches.length > 1) return;
                            const { clientX: x, clientY: y } = e.touches[0];
                            const minuteur = setTimeout(() => {
                                appuiRef.current.attrape = true;
                                setDragState({ from: index, over: index });
                            }, DUREE_APPUI_LONG);
                            appuiRef.current = { x, y, from: index, attrape: false, minuteur };
                        }}
                        onTouchMove={(e) => {
                            const appui = appuiRef.current;
                            if (!appui) return;
                            const t = e.touches[0];
                            if (appui.attrape) {
                                setDragState({ from: appui.from, over: carteSousLeDoigt(t) });
                            } else if (Math.hypot(t.clientX - appui.x, t.clientY - appui.y) > TOLERANCE_APPUI) {
                                annulerAppui(); // Le doigt bouge tout de suite : c'est un défilement
                            }
                        }}
                        onTouchEnd={(e) => {
                            const appui = appuiRef.current;
                            annulerAppui();
                            if (!appui?.attrape) return; // Simple tap: let click event fire to navigate

                            e.preventDefault(); // Drag gesture: prevent click navigation
                            reorder(appui.from, carteSousLeDoigt(e.changedTouches[0]));
                        }}
                        onTouchCancel={annulerAppui}
                        style={{
                            cursor: autoriseAModifier ? "grab" : "default",
                            userSelect: autoriseAModifier ? "none" : "auto",
                            WebkitTouchCallout: autoriseAModifier ? "none" : "default",
                            opacity: isDragging ? 0.4 : 1,
                            outline: isOver ? "2px dashed var(--primary-color)" : "none",
                            outlineOffset: "2px",
                            borderRadius: "8px",
                            transition: "opacity 0.15s ease",
                        }}
                    >
                        <AssoCard
                            asso_id={asso.asso_id}
                            mandat={asso.mandat}
                            role={asso.role}
                            img={asso.img}
                            isEditMode={false}
                            onEditAsso={() => {}}
                        />
                    </div>
                );
            })}
        </div>
    );
}

function AssosDnd({ id, autoriseAModifier, initActuel, initAncien }) {
    const [actuel, setActuel] = useState(initActuel);
    const [ancien, setAncien] = useState(initAncien);

    return (
        <>
            <OngletTemplate
                titre="Associations"
                avecTooltip={true}
                tooltipContent="Cliquez-glissez les associations pour les réordonner (appui long sur mobile)"
            >
                <AssosList
                    id={id}
                    autoriseAModifier={autoriseAModifier}
                    list={actuel}
                    setList={setActuel}
                    type="actuel"
                />
            </OngletTemplate>
            <OngletTemplate
                titre="Associations passées"
                avecTooltip={true}
                tooltipContent="Cliquez-glissez les associations pour les réordonner (appui long sur mobile)"
            >
                <AssosList
                    id={id}
                    autoriseAModifier={autoriseAModifier}
                    list={ancien}
                    setList={setAncien}
                    type="ancien"
                />
            </OngletTemplate>
        </>
    );
}
