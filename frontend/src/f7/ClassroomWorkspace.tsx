/**
 * F7 slice mount for the Classroom panel.
 *
 * Rendered at `/app/f7` by `main.tsx` until the section is moved into the F1App
 * shell. It boots the staff session with `GET /auth/me` (CSRF stays in memory),
 * renders the panel and never asks for a Classroom credential.
 */

import { useEffect, useState } from "react";
import { Link } from "react-router";

import type { Session } from "../api";
import { ClassroomPanel } from "./ClassroomPanel";
import { describeClassroomError, ensureClassroomSession } from "./client";

export function ClassroomWorkspace() {
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    document.title = "Classroom | Assessment Studio 2.0";
  }, []);

  useEffect(() => {
    let active = true;
    ensureClassroomSession()
      .then((next) => {
        if (!active) return;
        setSession({ user_id: next.user_id, tenant_id: next.tenant_id, roles: next.roles });
      })
      .catch((caught: unknown) => {
        if (!active) return;
        setError(caught);
      });
    return () => {
      active = false;
    };
  }, [attempt]);

  const parts = error ? describeClassroomError(error) : null;

  return (
    <>
      <main id="contenido" tabIndex={-1} className="mx-auto max-w-6xl px-4 py-10 sm:px-8">
        <p className="badge badge-outline">Fase 7 · vista previa</p>
        <h1 className="mt-4 text-4xl font-bold tracking-tight">Classroom</h1>
        <p className="mt-3 max-w-prose leading-relaxed">
          Adaptador deshabilitado por defecto: la vista previa, los estados y la exportación manual
          funcionan sin credenciales. Publicar de verdad exige autorización institucional y un
          proyecto autorizado, que no forma parte de esta entrega.
        </p>

        <div className="mt-8 space-y-6">
          {parts ? (
            <div role="alert" className="alert alert-error alert-soft">
              <div className="min-w-0 space-y-2">
                {parts.code ? (
                  <p className="break-all font-mono text-xs font-semibold">{parts.code}</p>
                ) : null}
                <p className="break-words">{parts.message}</p>
              </div>
              <button
                type="button"
                className="btn btn-sm min-h-11 motion-reduce:transition-none"
                onClick={() => {
                  setError(null);
                  setAttempt((value) => value + 1);
                }}
              >
                Reintentar
              </button>
            </div>
          ) : null}

          {session ? <ClassroomPanel session={session} /> : null}

          {!session && !parts ? (
            <div aria-busy="true" aria-live="polite" className="space-y-3">
              <span className="sr-only">Cargando la sesión…</span>
              <div className="skeleton h-4 w-2/3" />
              <div className="skeleton h-4 w-1/2" />
            </div>
          ) : null}

          <p>
            <Link to="/app" className="btn min-h-11 motion-reduce:transition-none">
              Volver al panel
            </Link>
          </p>
        </div>
      </main>
    </>
  );
}
