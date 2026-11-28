import { useCallback, useEffect, useState } from "react";

import { listEnrollments } from "../api";
import type { Enrollment } from "../api";

export function useEnrollments(tenantId: string, groupId: string) {
  const [enrollments, setEnrollments] = useState<Enrollment[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    if (!groupId) return;
    let active = true;
    listEnrollments(tenantId, groupId).then(
      (next) => {
        if (!active) return;
        setEnrollments(next);
        setError(null);
        setLoading(false);
      },
      (caught: unknown) => {
        if (!active) return;
        setError(caught);
        setLoading(false);
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId, groupId, revision]);

  const reload = useCallback(() => {
    setLoading(true);
    setRevision((current) => current + 1);
  }, []);

  return { enrollments, setEnrollments, loading, error, reload };
}
