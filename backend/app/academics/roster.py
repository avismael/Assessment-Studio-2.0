import csv
import io
import re
from dataclasses import dataclass, field

MAX_BYTES = 1_048_576
MAX_ROWS = 1000
_NIE = re.compile(r"^[0-9A-Za-z-]{1,32}$")


class RosterError(ValueError):
    pass


@dataclass
class RosterRow:
    line: int
    nie: str
    first_name: str
    last_name: str
    errors: list[str] = field(default_factory=list)
    status: str = "new"


def parse(body: bytes) -> list[RosterRow]:
    if len(body) > MAX_BYTES:
        raise RosterError("import too large")
    try:
        content = body.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise RosterError("CSV must be UTF-8") from None
    reader = csv.reader(io.StringIO(content, newline=""))
    header = next(reader, None)
    if header is None or [cell.strip().lower() for cell in header] != [
        "nie",
        "first_name",
        "last_name",
    ]:
        raise RosterError("CSV header must be nie,first_name,last_name")

    rows: list[RosterRow] = []
    seen: set[str] = set()
    try:
        for line, record in enumerate(reader, start=2):
            if not any(cell.strip() for cell in record):
                continue
            if len(rows) >= MAX_ROWS:
                raise RosterError("import has too many rows")
            row = RosterRow(
                line=line,
                nie=record[0].strip() if record else "",
                first_name=record[1].strip() if len(record) > 1 else "",
                last_name=record[2].strip() if len(record) > 2 else "",
            )
            if len(record) != 3:
                row.errors.append("expected_three_columns")
            if not _NIE.fullmatch(row.nie):
                row.errors.append("invalid_nie")
            elif row.nie in seen:
                row.errors.append("duplicate_nie")
            else:
                seen.add(row.nie)
            for label, value in (
                ("first_name", row.first_name),
                ("last_name", row.last_name),
            ):
                if not 1 <= len(value) <= 100:
                    row.errors.append(f"invalid_{label}")
                elif any(ord(character) < 32 for character in value):
                    row.errors.append(f"invalid_{label}")
            rows.append(row)
    except csv.Error:
        raise RosterError("invalid CSV") from None
    if not rows:
        raise RosterError("import has no data rows")
    return rows
