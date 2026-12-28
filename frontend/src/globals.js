import { notifierErreur, notifierSucces } from "./notifications";

export const VP_GEEK_EMAIL = "vianney.decroux@etu.minesparis.psl.eu";

export async function copier(texte) {
    if (!texte) return;
    try {
        await navigator.clipboard.writeText(texte);
        notifierSucces("Copié");
    } catch {
        notifierErreur("Copie impossible. Sélectionnez le texte pour le copier.");
    }
}
