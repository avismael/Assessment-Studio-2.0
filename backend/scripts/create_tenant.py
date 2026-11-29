"""Create an institution and its first administrator from the operator CLI.

Run only against a disposable or controlled database with migrations applied:

    CREATE_TENANT=1 DATABASE_URL=postgresql+psycopg://... \
        uv run --locked python scripts/create_tenant.py \
        --slug acme --name "Academia Norte" --admin-email admin@example.test

The script refuses production unless `CREATE_TENANT_IN_PRODUCTION=1` is set for
the deliberate first bootstrap; it creates the tenant, user and admin membership
in one transaction and prints a random password once without storing it.
"""

import argparse
import re
from os import environ
from pathlib import Path
from secrets import token_urlsafe
from sys import path as sys_path

from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError

sys_path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.auth.domain import hash_password  # noqa: E402
from app.tenancy import domain, store  # noqa: E402

_SLUG = re.compile(r"^[a-z0-9-]{2,63}$")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create an institution with its first administrator."
    )
    parser.add_argument("--slug", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--admin-email", required=True)
    return parser.parse_args()


def main() -> None:
    if environ.get("CREATE_TENANT") != "1":
        raise SystemExit("Set CREATE_TENANT=1 to confirm institutional provisioning.")
    production = environ.get("APP_ENV", "development").lower() in {
        "production",
        "prod",
    }
    if production and environ.get("CREATE_TENANT_IN_PRODUCTION") != "1":
        raise SystemExit(
            "Refusing to create institutions with APP_ENV=production. "
            "Set CREATE_TENANT_IN_PRODUCTION=1 for the deliberate first bootstrap."
        )

    args = parse_args()
    slug = args.slug.strip()
    name = " ".join(args.name.split())
    email = domain.normalize_email(args.admin_email)
    if not _SLUG.fullmatch(slug):
        raise SystemExit("Slug must match ^[a-z0-9-]{2,63}$.")
    if not 1 <= len(name) <= 200:
        raise SystemExit("Institution name must contain 1 to 200 characters.")
    if not domain.valid_email(email):
        raise SystemExit("Administrator email is not valid.")

    url = environ.get("DATABASE_URL", "")
    if not url.startswith("postgresql+psycopg://"):
        raise SystemExit("DATABASE_URL must use the postgresql+psycopg driver.")

    password = token_urlsafe(12)
    encoded = hash_password(password)
    engine = create_engine(url, hide_parameters=True)
    try:
        with engine.begin() as conn:
            provisioned = store.provision_tenant(conn, slug, name, email, encoded)
    except IntegrityError as error:
        if getattr(error.orig, "sqlstate", None) == "23505":
            raise SystemExit(
                "Institution not created: slug or administrator email already exists."
            ) from None
        raise
    finally:
        engine.dispose()

    print(f"Institución creada: {provisioned.tenant_id} (slug {slug})")
    print(f"Administrador: {provisioned.user_id} {provisioned.email}")
    print(f"Contraseña inicial (se muestra una sola vez): {password}")


if __name__ == "__main__":
    main()
