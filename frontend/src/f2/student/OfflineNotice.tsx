/**
 * Persistent offline banner for the student portal.
 *
 * It only reports the browser's connection state and the rules that already
 * exist in F2: answers live in the IndexedDB queue of `queue.ts` and are flushed
 * when the connection returns, and the server owns the deadline. This component
 * adds no second queue, no storage and no new submission path: an attempt can
 * never be delivered offline.
 */

import { useEffect, useState } from "react";

function isOffline(): boolean {
  return typeof navigator !== "undefined" && navigator.onLine === false;
}

export function OfflineNotice() {
  const [offline, setOffline] = useState(isOffline);

  useEffect(() => {
    function handleOnline() {
      setOffline(false);
    }
    function handleOffline() {
      setOffline(true);
    }
    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
    };
  }, []);

  if (!offline) return null;

  return (
    <div role="alert" className="alert alert-warning alert-soft mb-4">
      <div className="min-w-0 space-y-1">
        <p className="font-semibold">Sin conexión.</p>
        <p className="leading-relaxed">
          Tus respuestas se guardan en este dispositivo y se envían solas cuando vuelva la conexión.
          El servidor decide el plazo: una entrega fuera de plazo no se acepta, así que no cierres
          esta pestaña ni borres los datos del navegador.
        </p>
      </div>
    </div>
  );
}
