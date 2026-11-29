import type {
  Enrollment,
  Group,
  ImportStatus,
  Invitation,
  InvitationRole,
} from "./api";

export const DEMO_TENANTS = [
  { id: "00000000-0000-4000-8000-000000000001", slug: "demo-north", label: "Demo Norte" },
  { id: "00000000-0000-4000-8000-000000000002", slug: "demo-south", label: "Demo Sur" },
] as const;

export const MANUAL_TENANT = "manual";

export const SYNTHETIC_WARNING =
  "Datos sintéticos. Esta vista previa no es producción y no contiene información de estudiantes reales.";

export function tenantLabel(tenantId: string): string {
  const demo = DEMO_TENANTS.find((tenant) => tenant.id === tenantId);
  return demo ? `${demo.label} (${demo.slug})` : `Institución ${tenantId.slice(0, 8)}…`;
}

const uuidPattern =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function isInstitutionId(value: string): boolean {
  return uuidPattern.test(value.trim());
}

const roleLabels: Record<string, string> = {
  admin: "Administración",
  teacher: "Docente",
  director: "Dirección",
  supervisor: "Supervisión",
  committee: "Comité",
  curator: "Curador",
};

export function roleLabel(role: string): string {
  return roleLabels[role] ?? role;
}

export function canManageGroups(roles: string[]): boolean {
  return roles.includes("admin") || roles.includes("teacher");
}

export function canManageSubjects(roles: string[]): boolean {
  return roles.includes("admin");
}

export function canManageCurriculum(roles: string[]): boolean {
  return roles.includes("admin");
}

export function canReadAllGroups(roles: string[]): boolean {
  return roles.includes("admin") || roles.includes("director");
}

export function canManageInvitations(roles: string[]): boolean {
  return roles.includes("admin");
}

export const INVITABLE_ROLES: ReadonlyArray<{ value: InvitationRole; label: string }> = [
  { value: "teacher", label: "Docente" },
  { value: "director", label: "Dirección" },
  { value: "supervisor", label: "Supervisión" },
  { value: "committee", label: "Comité" },
  { value: "curator", label: "Curador" },
];

export function groupLabel(group: Group): string {
  return `${group.school_year} · ${group.grade}° ${group.section}`;
}

export function fullName(enrollment: Enrollment): string {
  return `${enrollment.first_name} ${enrollment.last_name}`;
}

export interface ImportStatusLabel {
  label: string;
  badge: string;
}

const importStatuses: Record<ImportStatus, ImportStatusLabel> = {
  new: { label: "Nuevo", badge: "badge-info" },
  existing: { label: "Ya existe", badge: "badge-warning" },
  already_enrolled: { label: "Ya inscrito", badge: "badge-neutral" },
  enrolled: { label: "Inscrito", badge: "badge-success" },
  invalid: { label: "Inválido", badge: "badge-error" },
};

export function importStatusLabel(status: ImportStatus): ImportStatusLabel {
  return importStatuses[status];
}

export function invitationStatus(
  invitation: Pick<Invitation, "accepted_at" | "expires_at">,
): ImportStatusLabel {
  if (invitation.accepted_at) return { label: "Aceptada", badge: "badge-success" };
  const expiresAt = new Date(invitation.expires_at).getTime();
  if (Number.isFinite(expiresAt) && expiresAt <= Date.now()) {
    return { label: "Vencida", badge: "badge-warning" };
  }
  return { label: "Pendiente", badge: "badge-info" };
}

export function formatInvitationDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("es-SV", { dateStyle: "medium" }).format(date);
}

export interface ErrorParts {
  code: string | null;
  message: string;
}

export function errorParts(error: unknown): ErrorParts {
  if (typeof error === "object" && error !== null) {
    const candidate = error as { code?: unknown; message?: unknown };
    const hasEnvelopeCode = typeof candidate.code === "string" || candidate.code === null;
    if (hasEnvelopeCode && typeof candidate.message === "string") {
      return {
        code: typeof candidate.code === "string" && candidate.code ? candidate.code : null,
        message: candidate.message || "La API devolvió un error.",
      };
    }
  }
  return {
    code: null,
    message: "Ocurrió un error inesperado. Reintentá la operación.",
  };
}
