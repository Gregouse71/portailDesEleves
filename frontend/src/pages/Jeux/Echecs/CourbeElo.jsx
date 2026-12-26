import { useEffect, useRef, useState } from "react";

const HAUTEUR = 260;
const MARGE = { haut: 16, droite: 56, bas: 28, gauche: 44 };
const JOUR = 24 * 3600 * 1000;

/** Graduations rondes (1, 2 ou 5 × 10^n) couvrant [min, max]. */
function graduations(min, max, nb = 4) {
    const brut = Math.max(10, (max - min) / nb);
    const puissance = 10 ** Math.floor(Math.log10(brut));
    const pas = [1, 2, 5, 10].map((m) => m * puissance).find((p) => p >= brut);
    const debut = Math.floor(min / pas) * pas;
    const fin = Math.ceil(max / pas) * pas;
    return Array.from({ length: Math.round((fin - debut) / pas) + 1 }, (_, i) => debut + i * pas);
}

/** Fréquence des relevés selon la durée totale (en jours), pour garder une courbe lisible (60 à 70 points). */
const PERIODES = [
    { dureeMax: 3, fin: (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate(), d.getHours() + 1) - 1 },
    { dureeMax: 60, fin: (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1) - 1 },
    {
        dureeMax: 420, // fin de semaine
        fin: (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + 7 - ((d.getDay() + 6) % 7)) - 1,
    },
    { dureeMax: Infinity, fin: (d) => new Date(d.getFullYear(), d.getMonth() + 1, 1) - 1 },
];

/**
 * Relève l'ELO à la fin de chaque période, de la première partie à maintenant. Une période sans partie
 * garde l'ELO précédent : une longue pause se voit donc comme un palier.
 */
function releverElo(historique, maintenant) {
    const parties = historique.map((h) => ({ ...h, t: new Date(h.date).getTime() }));
    const duree = (maintenant - parties[0].t) / JOUR;
    if (duree < 1) return [...parties, { ...parties[parties.length - 1], t: maintenant }];

    const { fin } = PERIODES.find((p) => duree <= p.dureeMax);
    // On part de la première partie elle-même, sinon une unique soirée de jeu se réduirait à un trait plat
    const points = [parties[0]];
    let suivante = 0; // indice de la prochaine partie à compter
    let t = parties[0].t - 1;
    while (t < maintenant) {
        t = fin(new Date(t + 1));
        while (suivante < parties.length && parties[suivante].t <= t) suivante++;
        points.push({ ...parties[suivante - 1], t: Math.min(t, maintenant) });
    }
    return points;
}

/**
 * Chemin SVG lisse passant par tous les points (cubique monotone de Fritsch-Carlson) :
 * contrairement à une spline classique, il n'invente pas de sommets que l'ELO n'a jamais atteints.
 */
function cheminLisse(points) {
    const pentes = points.slice(1).map((p, i) => (p.y - points[i].y) / Math.max(1e-6, p.x - points[i].x));
    const tangentes = points.map((_, i) => {
        const [avant, apres] = [pentes[i - 1], pentes[i]];
        if (avant === undefined || apres === undefined) return avant ?? apres;
        return avant * apres <= 0 ? 0 : (2 * avant * apres) / (avant + apres);
    });
    return points.reduce((chemin, p, i) => {
        if (i === 0) return `M${p.x},${p.y}`;
        const q = points[i - 1];
        const dx = (p.x - q.x) / 3;
        return `${chemin}C${q.x + dx},${q.y + dx * tangentes[i - 1]} ${p.x - dx},${p.y - dx * tangentes[i]} ${p.x},${p.y}`;
    }, "");
}

/**
 * Courbe de l'ELO au cours du temps, jusqu'à aujourd'hui.
 * @param historique : [{date, elo}] par date croissante, au moins 2 éléments
 */
export default function CourbeElo({ historique }) {
    const conteneurRef = useRef(null);
    const [largeur, setLargeur] = useState(600);
    const [maintenant] = useState(() => Date.now());
    const [survol, setSurvol] = useState(null); // point survolé

    useEffect(() => {
        const observateur = new ResizeObserver(([entree]) => setLargeur(entree.contentRect.width));
        observateur.observe(conteneurRef.current);
        return () => observateur.disconnect();
    }, []);

    const derniereDate = new Date(historique[historique.length - 1].date).getTime();
    const valeurs = releverElo(historique, Math.max(maintenant, derniereDate + 1)); // si l'horloge du PC retarde
    const elos = valeurs.map((v) => v.elo);
    const [debut, fin] = [valeurs[0].t, valeurs[valeurs.length - 1].t];
    const ticksY = graduations(Math.min(...elos), Math.max(...elos) + 1);
    const [yMin, yMax] = [ticksY[0], ticksY[ticksY.length - 1]];

    const x = (t) => MARGE.gauche + ((t - debut) / Math.max(1, fin - debut)) * (largeur - MARGE.gauche - MARGE.droite);
    const y = (elo) => HAUTEUR - MARGE.bas - ((elo - yMin) / (yMax - yMin)) * (HAUTEUR - MARGE.haut - MARGE.bas);
    const points = valeurs.map((v) => ({ ...v, x: x(v.t), y: y(v.elo) }));
    const dernier = points[points.length - 1];
    const evolutions = points.filter((p, i) => p.elo !== points[i - 1]?.elo); // seuls points à survoler

    const nbTicksX = largeur < 450 ? 2 : 4;
    const ticksX = Array.from({ length: nbTicksX }, (_, i) => debut + ((fin - debut) * i) / (nbTicksX - 1));
    const formatDate = (t) =>
        fin - debut < 2 * JOUR
            ? new Date(t).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })
            : new Date(t).toLocaleDateString("fr-FR", {
                  day: "numeric",
                  month: "short",
                  ...(fin - debut > 300 * JOUR && { year: "2-digit" }),
              });

    const onPointerMove = (e) => {
        const px = e.clientX - e.currentTarget.getBoundingClientRect().left;
        setSurvol(evolutions.reduce((a, b) => (Math.abs(b.x - px) < Math.abs(a.x - px) ? b : a)));
    };

    return (
        <div className="echecs-courbe" ref={conteneurRef}>
            <svg
                width={largeur}
                height={HAUTEUR}
                role="img"
                aria-label={`Évolution de l'ELO sur ${historique.length} parties, de ${elos[0]} à ${dernier.elo}`}
                onPointerMove={onPointerMove}
                onPointerLeave={() => setSurvol(null)}
            >
                {ticksY.map((t) => (
                    <g key={t}>
                        <line
                            className="echecs-courbe-grille"
                            x1={MARGE.gauche}
                            x2={largeur - MARGE.droite}
                            y1={y(t)}
                            y2={y(t)}
                        />
                        <text x={MARGE.gauche - 8} y={y(t)} textAnchor="end" dominantBaseline="middle">
                            {t}
                        </text>
                    </g>
                ))}
                {ticksX.map((t) => (
                    <text key={t} x={x(t)} y={HAUTEUR - 8} textAnchor="middle">
                        {formatDate(t)}
                    </text>
                ))}

                {survol && (
                    <line
                        className="echecs-courbe-repere"
                        x1={survol.x}
                        x2={survol.x}
                        y1={MARGE.haut}
                        y2={HAUTEUR - MARGE.bas}
                    />
                )}
                <path className="echecs-courbe-ligne" d={cheminLisse(points)} />
                <circle className="echecs-courbe-point" cx={dernier.x} cy={dernier.y} r={4} />
                <text className="echecs-courbe-dernier" x={dernier.x + 10} y={dernier.y} dominantBaseline="middle">
                    {dernier.elo}
                </text>
                {survol && <circle className="echecs-courbe-point" cx={survol.x} cy={survol.y} r={5} />}
            </svg>

            {survol && (
                <div
                    className="echecs-courbe-bulle"
                    style={{
                        left: Math.min(Math.max(survol.x, 50), largeur - 50),
                        top: survol.y < 80 ? survol.y + 14 : survol.y - 64,
                    }}
                >
                    <strong>{survol.elo}</strong>
                    <br />
                    <span className="text-muted">{new Date(survol.date).toLocaleDateString("fr-FR")}</span>
                </div>
            )}
        </div>
    );
}
