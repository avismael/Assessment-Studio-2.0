import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router";

import { clearSessionToken, logout, setUnauthorizedHandler } from "../api";
import type { Session } from "../api";
import { errorParts } from "../demo";
import { AcceptInvitation } from "./AcceptInvitation";
import { Dashboard } from "./Dashboard";
import { Guide } from "./Guide";
import { TeacherWorkspace } from "../f2/teacher/TeacherWorkspace";
import { LivePanel } from "../f3/LivePanel";
import { AiWorkspace } from "../f4/AiWorkspace";
import { HybridWorkspace } from "../f5/HybridWorkspace";
import { AnalyticsWorkspace } from "../f6/AnalyticsWorkspace";
import { ClassroomPanel } from "../f7/ClassroomPanel";
import { LoginScreen } from "./LoginScreen";

export function F1App() {
  const { pathname } = useLocation();
  const [session, setSession] = useState<Session | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [loggingOut, setLoggingOut] = useState(false);
  const headingRef = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setSession(null);
      setLoggingOut(false);
      setNotice("La sesión venció o no es válida. Volvé a iniciar sesión.");
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  useEffect(() => {
    if (session) headingRef.current?.focus();
  }, [session]);

  function handleAuthenticated(nextSession: Session) {
    setNotice(null);
    setSession(nextSession);
  }

  async function handleLogout() {
    setLoggingOut(true);
    try {
      await logout();
      setNotice(null);
    } catch (caught) {
      const parts = errorParts(caught);
      if (parts.code !== "invalid_session") {
        setNotice(`No se pudo cerrar la sesión en el servidor. ${parts.message}`);
      }
    } finally {
      clearSessionToken();
      setSession(null);
      setLoggingOut(false);
    }
  }

  if (pathname === "/app/accept" || pathname === "/app/accept/") {
    return <AcceptInvitation onAuthenticated={handleAuthenticated} />;
  }

  if (!session) {
    return <LoginScreen notice={notice} onAuthenticated={handleAuthenticated} />;
  }

  if (pathname.startsWith("/app/guia")) {
    return <Guide session={session} />;
  }

  if (pathname.startsWith("/app/f2")) {
    return <TeacherWorkspace session={session} />;
  }

  if (pathname.startsWith("/app/f3")) {
    return <LivePanel session={session} />;
  }

  if (pathname.startsWith("/app/f4")) {
    return <AiWorkspace session={session} />;
  }

  if (pathname.startsWith("/app/f5")) {
    return <HybridWorkspace session={session} />;
  }

  if (pathname.startsWith("/app/f6")) {
    return <AnalyticsWorkspace session={session} />;
  }

  if (pathname.startsWith("/app/f7")) {
    return <ClassroomPanel session={session} />;
  }

  return (
    <Dashboard
      session={session}
      headingRef={headingRef}
      onLogout={() => void handleLogout()}
      loggingOut={loggingOut}
    />
  );
}
