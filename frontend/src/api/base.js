import { notifierErreur } from "../notifications";

export const BASE_URL = "";
export const API_BASE_URL = `${BASE_URL}/api`;
export const UPLOAD_BASE_URL = `${BASE_URL}/upload`;
export const SOIFGUARD_BASE_URL = `${API_BASE_URL}/soifguard`;
export const SOCKET_BASE_URL = `${BASE_URL}`;

/**
 * Traite une réponse HTTP fetch et lève une erreur explicite si le statut n'est pas OK.
 * @param {Response} response - Objet Response renvoyé par fetch
 * @returns {Promise<any>} Données JSON de la réponse
 */
export async function handleResponse(response) {
    if (!response.ok) {
        let errorMessage = "Erreur inconnue";
        const contentType = response.headers.get("content-type");
        if (contentType && contentType.includes("application/json")) {
            const errorData = await response.json();
            errorMessage = errorData.message || errorMessage;
        } else {
            const textError = await response.text();
            console.error("Server returned non-JSON error:", textError.substring(0, 100));
            errorMessage = `Error ${response.status}: ${response.statusText}`;
        }
        const error = new Error(errorMessage);
        error.response = response;
        throw error;
    }
    return response.json();
}

// Utilisés quand le serveur n'explique pas son refus
const MESSAGES_PAR_STATUT = {
    400: "Demande invalide.",
    401: "Vous n'êtes plus connecté. Rechargez la page pour vous reconnecter.",
    403: "Vous n'avez pas la permission de faire cette action.",
    404: "Élément introuvable.",
    413: "Fichier trop volumineux.",
    429: "Trop de tentatives. Réessayez dans une minute.",
};

/**
 * Transforme une réponse en échec en erreur dont le message est affichable.
 * @param {Response} response
 * @returns {Promise<Error>} Erreur avec `response`, et `estJson` si le serveur a répondu en JSON
 */
async function lireErreur(response) {
    const corps = await response.json().catch(() => null);
    const explication = [corps?.message, corps?.error, corps?.erreur].find((m) => typeof m === "string" && m);
    const erreur = new Error(
        explication ?? MESSAGES_PAR_STATUT[response.status] ?? `Erreur du serveur (${response.status}).`,
    );
    erreur.response = response;
    erreur.estJson = corps !== null;
    return erreur;
}

/**
 * Envoie une requête d'écriture. Un échec est notifié à l'utilisateur, puis :
 * - si le serveur a répondu en JSON, la fonction renvoie `undefined` ;
 * - sinon (erreur interne, réseau coupé), elle lève l'erreur.
 *
 * Avec `gereParLaPage`, rien n'est notifié et l'erreur est toujours levée : à la page d'afficher `error.message`.
 */
async function envoyer(method, segments, corps, { gereParLaPage = false } = {}) {
    let response;
    try {
        response = await fetch(segments.join("/"), { method, credentials: "include", ...corps });
    } catch (cause) {
        console.error("Erreur réseau :", cause);
        const erreur = new Error("Impossible de contacter le serveur. Vérifiez votre connexion.", { cause });
        if (!gereParLaPage) notifierErreur(erreur.message);
        throw erreur;
    }
    if (response.ok) return response.json();

    const erreur = await lireErreur(response);
    console.error("Erreur API :", erreur.message);
    if (gereParLaPage) throw erreur;
    notifierErreur(erreur.message);
    if (!erreur.estJson) throw erreur;
}

const enJson = (data) => ({ body: JSON.stringify(data), headers: { "Content-Type": "application/json" } });

/**
 * Crée une fonction d'appel API POST envoyant du JSON.
 * @param {string} route - URL de base de la route
 * @param {{ gereParLaPage?: boolean }} [options] - Voir `envoyer`
 * @returns {(data?: object, ...params: Array<string|number>) => Promise<any>}
 */
export function createApiPost(route, options) {
    return (data, ...params) => envoyer("POST", [route, ...params], enJson(data), options);
}

/**
 * Crée une fonction d'appel API POST envoyant un objet FormData (multipart/form-data).
 * @param {string} route - URL de base de la route
 * @param {{ gereParLaPage?: boolean }} [options] - Voir `envoyer`
 * @returns {(data: FormData, ...params: Array<string|number>) => Promise<any>}
 */
export function createApiPostFormData(route, options) {
    return (data, ...params) => envoyer("POST", [route, ...params], { body: data }, options);
}

/**
 * Crée une fonction d'appel API GET avec paramètres de requête (query string) et paramètres d'URL.
 * @param {string} route - URL de base de la route
 * @param {boolean} [getFile=false] - Si true, déclenche le téléchargement du fichier renvoyé (CSV, etc.)
 * @returns {(data?: object, ...params: Array<string|number>) => Promise<any>}
 */
export function createApiGet(route, getFile = false) {
    return async (data, ...params) => {
        try {
            const cleanData = data
                ? Object.fromEntries(Object.entries(data).filter(([, v]) => v !== undefined && v !== null))
                : {};
            const search_param = new URLSearchParams(cleanData);
            const string = search_param.toString();
            const url = `${[route, ...params].join("/")}${string ? `?${string}` : ""}`;
            const response = await fetch(url, {
                method: "GET",
                headers: { "Content-Type": "application/json" },
                credentials: "include",
            });

            if (!response.ok) throw await lireErreur(response);
            if (getFile) {
                const blob = await response.blob();
                const contentDisposition = response.headers.get("Content-Disposition");
                let filename = "download.csv";
                if (contentDisposition) {
                    const filenameMatch = contentDisposition.match(/(?:filename\*?|filename)=(?:"([^"]+)"|([^;]+))/i);
                    if (filenameMatch) {
                        filename = (filenameMatch[1] || filenameMatch[2]).trim();
                    }
                }

                const link = document.createElement("a");
                const urlObject = window.URL.createObjectURL(blob);
                link.href = urlObject;
                link.download = filename;
                document.body.appendChild(link);
                link.click();
                document.body.removeChild(link);
                window.URL.revokeObjectURL(urlObject);

                return true;
            } else {
                return await response.json();
            }
        } catch (erreur) {
            console.error("Erreur réseau :", erreur);
            throw erreur;
        }
    };
}

/**
 * Crée une fonction d'appel API DELETE.
 * @param {string} route - URL de base de la route
 * @param {{ gereParLaPage?: boolean }} [options] - Voir `envoyer`
 * @returns {(...params: Array<string|number>) => Promise<any>}
 */
export function createApiDelete(route, options) {
    const headers = { "Content-Type": "application/json" };
    return (...params) => envoyer("DELETE", [route, ...params], { headers }, options);
}

/**
 * Crée une fonction d'appel API PUT envoyant du JSON.
 * @param {string} route - URL de base de la route
 * @param {{ gereParLaPage?: boolean }} [options] - Voir `envoyer`
 * @returns {(data?: object, ...params: Array<string|number>) => Promise<any>}
 */
export function createApiPut(route, options) {
    return (data, ...params) => envoyer("PUT", [route, ...params], enJson(data), options);
}

/**
 * Crée une fonction d'appel API PATCH envoyant du JSON.
 * @param {string} route - URL de base de la route
 * @param {{ gereParLaPage?: boolean }} [options] - Voir `envoyer`
 * @returns {(data?: object, ...params: Array<string|number>) => Promise<any>}
 */
export function createApiPatch(route, options) {
    return (data, ...params) => envoyer("PATCH", [route, ...params], enJson(data), options);
}
