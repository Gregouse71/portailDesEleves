// Notifications affichées en bas de l'écran par <Notifications />.
// Utilisable partout, même hors d'un composant : notifierSucces("Enregistré"), notifierErreur("Échec")

const NB_MAX = 4;

let notifications = [];
let prochainId = 1;
const abonnes = new Set();

function publier(suivantes) {
    notifications = suivantes;
    abonnes.forEach((prevenir) => prevenir());
}

function notifier(type, message) {
    // Un message déjà affiché est relancé plutôt que dupliqué
    const autres = notifications.filter((n) => n.type !== type || n.message !== message);
    publier([...autres, { id: prochainId++, type, message }].slice(-NB_MAX));
}

export const notifierSucces = (message) => notifier("succes", message);
export const notifierErreur = (message) => notifier("erreur", message);

export const fermerNotification = (id) => publier(notifications.filter((n) => n.id !== id));

export const lireNotifications = () => notifications;

export const abonnerNotifications = (prevenir) => {
    abonnes.add(prevenir);
    return () => abonnes.delete(prevenir);
};
