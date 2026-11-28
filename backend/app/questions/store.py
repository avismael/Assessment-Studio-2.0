import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection


@dataclass(frozen=True)
class QuestionSummary:
    id: UUID
    subject_id: UUID
    type: str
    stem: str
    points: Decimal
    bloom: str
    difficulty: int
    tags: list[str]
    version: int
    created_at: datetime


@dataclass(frozen=True)
class QuestionVersion:
    id: UUID
    version_id: UUID
    version: int
    subject_id: UUID
    owner_user_id: UUID
    type: str
    stem: str
    body: dict
    answer_key: dict
    points: Decimal
    bloom: str
    difficulty: int
    tags: list[str]
    created_at: datetime


@dataclass(frozen=True)
class QuestionHeader:
    id: UUID
    subject_id: UUID
    owner_user_id: UUID


def question(
    conn: Connection, tenant_id: UUID, question_id: UUID
) -> QuestionHeader | None:
    row = conn.execute(
        text("""
            SELECT id, subject_id, owner_user_id
            FROM questions
            WHERE tenant_id = :tenant AND id = :question
        """),
        {"tenant": tenant_id, "question": question_id},
    ).one_or_none()
    return QuestionHeader(*row) if row else None


def summaries(
    conn: Connection,
    tenant_id: UUID,
    *,
    owner_user_id: UUID | None = None,
    subject_id: UUID | None = None,
    question_type: str | None = None,
    bloom: str | None = None,
    difficulty: int | None = None,
    tag: str | None = None,
) -> list[QuestionSummary]:
    rows = conn.execute(
        text("""
            SELECT q.id, q.subject_id, v.type, v.stem, v.points, v.bloom,
                   v.difficulty, v.tags, v.version, v.created_at
            FROM questions AS q
            JOIN LATERAL (
                SELECT type, stem, points, bloom, difficulty, tags, version,
                       created_at
                FROM question_versions
                WHERE tenant_id = q.tenant_id AND question_id = q.id
                ORDER BY version DESC
                LIMIT 1
            ) AS v ON true
            WHERE q.tenant_id = :tenant
              AND q.owner_user_id = COALESCE(CAST(:owner AS uuid), q.owner_user_id)
              AND q.subject_id = COALESCE(CAST(:subject AS uuid), q.subject_id)
              AND (CAST(:type AS text) IS NULL OR v.type = CAST(:type AS text))
              AND (CAST(:bloom AS text) IS NULL OR v.bloom = CAST(:bloom AS text))
              AND (
                  CAST(:difficulty AS smallint) IS NULL
                  OR v.difficulty = CAST(:difficulty AS smallint)
              )
              AND v.tags @> CAST(:tags AS jsonb)
            ORDER BY v.created_at, q.id
        """),
        {
            "tenant": tenant_id,
            "owner": owner_user_id,
            "subject": subject_id,
            "type": question_type,
            "bloom": bloom,
            "difficulty": difficulty,
            "tags": json.dumps([tag] if tag else []),
        },
    )
    return [
        QuestionSummary(
            id=row.id,
            subject_id=row.subject_id,
            type=row.type,
            stem=row.stem,
            points=row.points,
            bloom=row.bloom,
            difficulty=row.difficulty,
            tags=row.tags,
            version=row.version,
            created_at=row.created_at,
        )
        for row in rows
    ]


def version(
    conn: Connection,
    tenant_id: UUID,
    question_id: UUID,
    number: int | None = None,
) -> QuestionVersion | None:
    row = conn.execute(
        text("""
            SELECT q.id AS question_id, v.id AS version_id, v.version,
                   q.subject_id, q.owner_user_id, v.type, v.stem, v.body,
                   v.answer_key, v.points, v.bloom, v.difficulty, v.tags,
                   v.created_at
            FROM questions AS q
            JOIN question_versions AS v
              ON v.tenant_id = q.tenant_id AND v.question_id = q.id
            WHERE q.tenant_id = :tenant AND q.id = :question
              AND (
                  CAST(:number AS integer) IS NULL
                  OR v.version = CAST(:number AS integer)
              )
            ORDER BY v.version DESC
            LIMIT 1
        """),
        {"tenant": tenant_id, "question": question_id, "number": number},
    ).one_or_none()
    if row is None:
        return None
    return QuestionVersion(
        id=row.question_id,
        version_id=row.version_id,
        version=row.version,
        subject_id=row.subject_id,
        owner_user_id=row.owner_user_id,
        type=row.type,
        stem=row.stem,
        body=row.body,
        answer_key=row.answer_key,
        points=row.points,
        bloom=row.bloom,
        difficulty=row.difficulty,
        tags=row.tags,
        created_at=row.created_at,
    )


Content = dict[str, object]


def create(
    conn: Connection,
    tenant_id: UUID,
    subject_id: UUID,
    owner_user_id: UUID,
    content: Content,
) -> QuestionVersion:
    header = conn.execute(
        text("""
            INSERT INTO questions (id, tenant_id, subject_id, owner_user_id)
            VALUES (gen_random_uuid(), :tenant, :subject, :owner)
            RETURNING id, subject_id, owner_user_id
        """),
        {"tenant": tenant_id, "subject": subject_id, "owner": owner_user_id},
    ).one()
    version_id, created_at = _insert_version(conn, tenant_id, header.id, 1, content)
    return QuestionVersion(
        id=header.id,
        version_id=version_id,
        version=1,
        subject_id=header.subject_id,
        owner_user_id=header.owner_user_id,
        **content,
        created_at=created_at,
    )


def append_version(
    conn: Connection,
    tenant_id: UUID,
    question_id: UUID,
    content: Content,
) -> QuestionVersion | None:
    header = conn.execute(
        text("""
            SELECT id, subject_id, owner_user_id
            FROM questions
            WHERE tenant_id = :tenant AND id = :question
            FOR UPDATE
        """),
        {"tenant": tenant_id, "question": question_id},
    ).one_or_none()
    if header is None:
        return None
    number = conn.scalar(
        text("""
            SELECT COALESCE(max(version), 0) + 1
            FROM question_versions
            WHERE tenant_id = :tenant AND question_id = :question
        """),
        {"tenant": tenant_id, "question": question_id},
    )
    version_id, created_at = _insert_version(
        conn, tenant_id, question_id, number, content
    )
    return QuestionVersion(
        id=header.id,
        version_id=version_id,
        version=number,
        subject_id=header.subject_id,
        owner_user_id=header.owner_user_id,
        **content,
        created_at=created_at,
    )


def _insert_version(
    conn: Connection,
    tenant_id: UUID,
    question_id: UUID,
    number: int,
    content: Content,
) -> tuple[UUID, datetime]:
    row = conn.execute(
        text("""
            INSERT INTO question_versions
                (id, tenant_id, question_id, version, type, stem, body,
                 answer_key, points, bloom, difficulty, tags)
            VALUES
                (gen_random_uuid(), :tenant, :question, :version, :type, :stem,
                 CAST(:body AS jsonb), CAST(:answer_key AS jsonb), :points,
                 :bloom, :difficulty, CAST(:tags AS jsonb))
            RETURNING id, created_at
        """),
        {
            "tenant": tenant_id,
            "question": question_id,
            "version": number,
            "type": content["type"],
            "stem": content["stem"],
            "body": json.dumps(content["body"], separators=(",", ":")),
            "answer_key": json.dumps(content["answer_key"], separators=(",", ":")),
            "points": content["points"],
            "bloom": content["bloom"],
            "difficulty": content["difficulty"],
            "tags": json.dumps(content["tags"], separators=(",", ":")),
        },
    ).one()
    return row.id, row.created_at
