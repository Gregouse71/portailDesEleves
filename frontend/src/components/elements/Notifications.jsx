import { useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { Toast, ToastContainer } from "react-bootstrap";
import { CheckCircleFill, ExclamationCircleFill } from "react-bootstrap-icons";
import { abonnerNotifications, fermerNotification, lireNotifications } from "../../notifications";
import "../../assets/styles/notifications.scss";

// Une erreur reste plus longtemps, pour avoir le temps de la lire
const TYPES = {
    succes: { Icone: CheckCircleFill, duree: 4000, role: "status" },
    erreur: { Icone: ExclamationCircleFill, duree: 10000, role: "alert" },
};

export default function Notifications() {
    const notifications = useSyncExternalStore(abonnerNotifications, lireNotifications);

    // Dans <body>, pour rester visible au-dessus des fenêtres modales
    return createPortal(
        <ToastContainer position="bottom-end" containerPosition="fixed" className="notifications p-3">
            {notifications.map(({ id, type, message }) => {
                const { Icone, duree, role } = TYPES[type];
                return (
                    <Toast
                        key={id}
                        className={`notification-${type}`}
                        role={role}
                        aria-live={role === "alert" ? "assertive" : "polite"}
                        autohide
                        delay={duree}
                        onClose={() => fermerNotification(id)}
                    >
                        <Toast.Body>
                            <Icone className="notification-icone" aria-hidden="true" />
                            <span className="notification-message">{message}</span>
                            <button
                                type="button"
                                className="notification-fermer"
                                aria-label="Fermer"
                                onClick={() => fermerNotification(id)}
                            >
                                ×
                            </button>
                        </Toast.Body>
                    </Toast>
                );
            })}
        </ToastContainer>,
        document.body,
    );
}
