# ADR 0009: Staff sessions are scoped to one institution

Status: Accepted for F1 T2.

A staff member selects an institution when signing in. The server verifies an
active user, institution, and membership before issuing a session. Staff who
belong to multiple institutions sign in again to work in a different one. This
adds friction but prevents ambient permissions from silently crossing
institution boundaries. Student sessions and platform administration are separate.

- Use Argon2id for individual passwords. Missing users and wrong credentials
  produce the same response; perform a password verification in both cases.
- Store only a digest of the opaque session credential. The browser receives the
  credential in a Secure, HttpOnly, SameSite cookie. Require the configured
  browser origin and a session-bound CSRF token for authenticated mutations.
- Recheck current roles on each request. Session context is not object
  authorization: a resource query must still constrain both institution and
  permitted object scope. Unrecognized roles grant nothing. T3 membership
  removal must revoke the affected sessions in the same transaction so that
  a future regrant cannot restore old credentials.
- Apply login limits before password verification. Keep request limits on the
  server and avoid exposing credentials, session tokens or personal identifiers
  in infrastructure logs.

T2 does not sign up users, provision memberships, implement SSO, or deliver
institutional invitations. Provisioning for the synthetic demo is tracked
separately in F1.
