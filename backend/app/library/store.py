"""Persistence for curated library items and their review transitions."""

import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

_COLUMNS = """
    id, subject_id, type, stem, body, answer_key, points, bloom, difficulty,
    tags, license, alt_text, source, status, created_by, reviewed_by,
    reviewed_at, review_note, created_at, updated_at
"""


@dataclass(frozen=True)
class LibraryItem:
    id: UUID
    subject_id: UUID
    type: str
    stem: str
    body: dict
    answer_key: dict
    points: Decimal
    bloom: str
    difficulty: int
    tags: list[str]
    license: str
    alt_text: str | None
    source: str | None
    status: str
    created_by: UUID
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    review_note: str | None
    created_at: datetime
    updated_at: datetime


def _item(row) -> LibraryItem:
    return LibraryItem(
        id=row[0],
        subject_id=row[1],
        type=row[2],
        stem=row[3],
        body=row[4],
        answer_key=row[5],
        points=row[6],
        bloom=row[7],
        difficulty=row[8],
        tags=list(row[9]),
        license=row[10],
        alt_text=row[11],
        source=row[12],
        status=row[13],
        created_by=row[14],
        reviewed_by=row[15],
        reviewed_at=row[16],
        review_note=row[17],
        created_at=row[18],
        updated_at=row[19],
    )


def create(
    conn: Connection,
    tenant_id: UUID,
    created_by: UUID,
    content: dict[str, Any],
) -> LibraryItem:
    row = conn.execute(
        text(f"""
            INSERT INTO library_items
                (id, tenant_id, subject_id, created_by, type, stem, body,
                 answer_key, points, bloom, difficulty, tags, license,
                 alt_text, source)
            VALUES
                (gen_random_uuid(), :tenant, :subject, :creator, :type, :stem,
                 CAST(:body AS jsonb), CAST(:answer_key AS jsonb), :points,
                 :bloom, :difficulty, CAST(:tags AS text[]), :license,
                 :alt_text, :source)
            RETURNING {_COLUMNS}
        """),
        {
            "tenant": tenant_id,
            "creator": created_by,
            "subject": content["subject_id"],
            "type": content["type"],
            "stem": content["stem"],
            "body": json.dumps(content["body"], separators=(",", ":")),
            "answer_key": json.dumps(content["answer_key"], separators=(",", ":")),
            "points": content["points"],
            "bloom": content["bloom"],
            "difficulty": content["difficulty"],
            "tags": content["tags"],
            "license": content["license"],
            "alt_text": content["alt_text"],
            "source": content["source"],
        },
    ).one()
    return _item(row)


def item(
    conn: Connection, tenant_id: UUID, item_id: UUID, *, lock: bool = False
) -> LibraryItem | None:
    row = conn.execute(
        text(f"""
            SELECT {_COLUMNS}
            FROM library_items
            WHERE tenant_id = :tenant AND id = :item
            {"FOR UPDATE" if lock else ""}
        """),
        {"tenant": tenant_id, "item": item_id},
    ).one_or_none()
    return _item(row) if row else None


def listed(
    conn: Connection,
    tenant_id: UUID,
    *,
    viewer_id: UUID,
    curator: bool,
    subject_id: UUID | None = None,
    status: str | None = None,
) -> list[LibraryItem]:
    rows = conn.execute(
        text(f"""
            SELECT {_COLUMNS}
            FROM library_items
            WHERE tenant_id = :tenant
              AND (
                  status = 'approved'
                  OR created_by = :viewer
                  OR CAST(:curator AS boolean)
              )
              AND (CAST(:subject AS uuid) IS NULL
                   OR subject_id = CAST(:subject AS uuid))
              AND (CAST(:status AS text) IS NULL
                   OR status = CAST(:status AS text))
            ORDER BY created_at, id
        """),
        {
            "tenant": tenant_id,
            "viewer": viewer_id,
            "curator": curator,
            "subject": subject_id,
            "status": status,
        },
    )
    return [_item(row) for row in rows]


def update_draft(
    conn: Connection,
    tenant_id: UUID,
    item_id: UUID,
    content: dict[str, Any],
) -> LibraryItem | None:
    row = conn.execute(
        text(f"""
            UPDATE library_items
            SET type = :type,
                stem = :stem,
                body = CAST(:body AS jsonb),
                answer_key = CAST(:answer_key AS jsonb),
                points = :points,
                bloom = :bloom,
                difficulty = :difficulty,
                tags = CAST(:tags AS text[]),
                license = :license,
                alt_text = :alt_text,
                source = :source,
                updated_at = now()
            WHERE tenant_id = :tenant AND id = :item AND status = 'draft'
            RETURNING {_COLUMNS}
        """),
        {
            "tenant": tenant_id,
            "item": item_id,
            "type": content["type"],
            "stem": content["stem"],
            "body": json.dumps(content["body"], separators=(",", ":")),
            "answer_key": json.dumps(content["answer_key"], separators=(",", ":")),
            "points": content["points"],
            "bloom": content["bloom"],
            "difficulty": content["difficulty"],
            "tags": content["tags"],
            "license": content["license"],
            "alt_text": content["alt_text"],
            "source": content["source"],
        },
    ).one_or_none()
    return _item(row) if row else None


def submit(conn: Connection, tenant_id: UUID, item_id: UUID) -> LibraryItem | None:
    row = conn.execute(
        text(f"""
            UPDATE library_items
            SET status = 'in_review', updated_at = now()
            WHERE tenant_id = :tenant AND id = :item AND status = 'draft'
            RETURNING {_COLUMNS}
        """),
        {"tenant": tenant_id, "item": item_id},
    ).one_or_none()
    return _item(row) if row else None


def approve(
    conn: Connection,
    tenant_id: UUID,
    item_id: UUID,
    reviewer_id: UUID,
    note: str | None,
) -> LibraryItem | None:
    row = conn.execute(
        text(f"""
            UPDATE library_items
            SET status = 'approved',
                reviewed_by = :reviewer,
                reviewed_at = now(),
                review_note = :note,
                updated_at = now()
            WHERE tenant_id = :tenant AND id = :item AND status = 'in_review'
            RETURNING {_COLUMNS}
        """),
        {
            "tenant": tenant_id,
            "item": item_id,
            "reviewer": reviewer_id,
            "note": note,
        },
    ).one_or_none()
    return _item(row) if row else None


def reject(
    conn: Connection,
    tenant_id: UUID,
    item_id: UUID,
    reviewer_id: UUID,
    note: str,
) -> LibraryItem | None:
    row = conn.execute(
        text(f"""
            UPDATE library_items
            SET status = 'rejected',
                reviewed_by = :reviewer,
                reviewed_at = now(),
                review_note = :note,
                updated_at = now()
            WHERE tenant_id = :tenant AND id = :item AND status = 'in_review'
            RETURNING {_COLUMNS}
        """),
        {
            "tenant": tenant_id,
            "item": item_id,
            "reviewer": reviewer_id,
            "note": note,
        },
    ).one_or_none()
    return _item(row) if row else None
