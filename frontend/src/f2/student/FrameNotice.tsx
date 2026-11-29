/**
 * T14 frame notice for the student portal.
 *
 * When the portal detects that it is embedded (`window.top !== window.self`),
 * it explains that the assessment must be opened in its own tab. It never tries
 * to escape the frame, never navigates the parent, never infers intent and never
 * blocks a normal exit: the notice is text plus a user-initiated link that opens
 * the current address in a new tab.
 */

import { useState } from "react";

export function FrameNotice() {
  const [embedded] = useState(() => window.top !== window.self);
  const [address] = useState(() => window.location.href);

  if (!embedded) return null;

  return (
    <section
      role="note"
      aria-labelledby="f5-frame-notice-heading"
      className="alert alert-warning alert-soft"
    >
      <div className="min-w-0 space-y-2 text-sm leading-relaxed">
        <h2 id="f5-frame-notice-heading" className="font-semibold">
          Abrí esta evaluación en su propia pestaña
        </h2>
        <p>
          El portal está abierto dentro de otro marco. Para rendir, abrí la evaluación en una
          pestaña propia del navegador. No cerramos ni cambiamos la página que te contiene.
        </p>
        <p className="break-words">
          Si el enlace no funciona, copiá esta dirección en una pestaña nueva:{" "}
          <code className="select-all break-all font-mono">{address}</code>
        </p>
        <p>
          <a
            href={address}
            target="_blank"
            rel="noopener noreferrer"
            className="link link-primary font-semibold"
          >
            Abrir en una pestaña nueva
          </a>
        </p>
        <p>
          Si no podés abrir otra pestaña, pedile ayuda a tu docente. Esta evaluación no se bloquea
          ni se cierra automáticamente.
        </p>
      </div>
    </section>
  );
}
