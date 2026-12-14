"""Country-specific versions of external CSV files.

A country-specific file (choice list with external file, or pull data file)
holds rows for many countries, told apart by a country column holding ISO3
codes. A survey built for a country gets, under the same filename:

1. the country's override file, if an admin uploaded one;
2. otherwise the file's rows for that country;
3. otherwise only the header row, and a warning, so the form still works and
   the user can upload their own file in the data collection tool.

A survey with no country (Global) gets the whole file, as before.

Files are parsed strictly (malformed quoting is an error, never repaired), and
the rows a country gets are copied byte for byte: the header and every kept
record keep their original quoting, line endings and byte order mark.
"""

from __future__ import annotations

import codecs
import csv
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any, Callable, Iterator

from django.conf import settings

STATUS_NOT_COUNTRY_SPECIFIC = "not_country_specific"
STATUS_GLOBAL = "global"
STATUS_COUNTRY_ROWS = "country_rows"
STATUS_OVERRIDE = "override"
STATUS_MISSING = "missing"

HEADER_READ_LIMIT = 256 * 1024
_BOM = b"\xef\xbb\xbf"
# One physical line, with its own line ending (CRLF, CR or LF) if it has one.
_LINE_RE = re.compile(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+")


class CountryFileError(ValueError):
    """A file cannot be used as a country-specific file."""


@dataclass(frozen=True)
class CountryContent:
    content: bytes
    status: str
    rows: int | None
    # Parent columns an override file lacks (it predates a parent change).
    missing_columns: tuple[str, ...] = ()


def _close_or_rewind(file_obj: Any, pending: bool) -> None:
    try:
        if pending:
            file_obj.seek(0)
        else:
            file_obj.close()
    except (AttributeError, OSError, ValueError):
        pass


def _is_pending(file_obj: Any) -> bool:
    # An upload not yet saved to storage must be rewound, not closed.
    return not getattr(file_obj, "_committed", True) or not hasattr(file_obj, "storage")


def _read(file_obj: Any, size: int) -> bytes:
    pending = _is_pending(file_obj)
    try:
        file_obj.open("rb")
    except FileNotFoundError as exc:
        raise CountryFileError("The file could not be found in storage.") from exc
    except (AttributeError, ValueError):
        pass
    try:
        if pending:
            file_obj.seek(0)
        content = file_obj.read(size)
    except OSError as exc:
        raise CountryFileError(f"The file could not be read: {exc}") from exc
    finally:
        _close_or_rewind(file_obj, pending)
    if isinstance(content, str):
        content = content.encode("utf-8")
    return content


def read_file_bytes(file_obj: Any, max_bytes: int | None = None) -> bytes:
    """Read a stored file or a pending upload, within the configured limit."""

    max_bytes = max_bytes or int(settings.EXTERNAL_CHOICE_FILE_MAX_BYTES)
    content = _read(file_obj, max_bytes + 1)
    if len(content) > max_bytes:
        raise CountryFileError(
            f"The file is larger than the {max_bytes / (1024 * 1024):g}MB limit."
        )
    return content


def _decode(content: bytes) -> str:
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CountryFileError("The file must be UTF-8 encoded CSV.") from exc


def _records(text: str) -> Iterator[tuple[list[str], str]]:
    """Yield ``(values, raw)`` for each CSV record of ``text``.

    ``raw`` is the record's exact text, line ending included, so records can
    be copied without being written out again. Quoted values may span lines.
    Parsing is strict: an unterminated quote or text after a closing quote is
    an error rather than being absorbed into a value.
    """

    consumed: list[str] = []

    def lines() -> Iterator[str]:
        for match in _LINE_RE.finditer(text):
            consumed.append(match.group())
            yield match.group()

    # The reader pulls only the lines one record needs, so ``consumed`` holds
    # exactly that record's text each time it returns.
    reader = csv.reader(lines(), strict=True)
    while True:
        try:
            values = next(reader)
        except StopIteration:
            return
        except csv.Error as exc:
            raise CountryFileError(
                f"The file is not valid CSV (line {reader.line_num}): {exc}."
            ) from exc
        raw = "".join(consumed)
        consumed.clear()
        yield values, raw


def _header(records: Iterator[tuple[list[str], str]]) -> tuple[list[str], str]:
    first = next(records, None)
    if first is None or not any(value.strip() for value in first[0]):
        raise CountryFileError("The file has no header row.")
    values, raw = first
    return [value.strip() for value in values], raw


def read_csv_headers(file_obj: Any) -> list[str]:
    """Return the stripped header names of a stored file or pending upload.

    Only the start of the file is read; the header may span lines (a quoted
    name containing a line break).
    """

    prefix = _read(file_obj, HEADER_READ_LIMIT)
    truncated = len(prefix) >= HEADER_READ_LIMIT
    try:
        # Not final when truncated: the cut may split a multi-byte character.
        text = codecs.getincrementaldecoder("utf-8-sig")().decode(
            prefix, final=not truncated
        )
    except UnicodeDecodeError as exc:
        raise CountryFileError("The file must be UTF-8 encoded CSV.") from exc
    try:
        headers, raw = _header(_records(text))
    except CountryFileError:
        if truncated:
            raise CountryFileError("The header row is too long.") from None
        raise
    if truncated and not raw.endswith(("\n", "\r")):
        raise CountryFileError("The header row is too long.")
    return headers


def _column_index(headers: list[str], column: str) -> int:
    try:
        return headers.index(str(column or "").strip())
    except ValueError as exc:
        raise CountryFileError(f"The file has no country column '{column}'.") from exc


def _is_blank(values: list[str]) -> bool:
    return not any(str(value).strip() for value in values)


def _scan(content: bytes) -> tuple[list[str], int]:
    """Return the header names and the number of data rows (blanks excluded)."""

    records = _records(_decode(content))
    headers, _raw = _header(records)
    return headers, sum(1 for values, _raw in records if not _is_blank(values))


def count_rows(content: bytes) -> int:
    """Count data rows (blank lines excluded)."""

    return _scan(content)[1]


def _country_codes(content: bytes, column: str) -> tuple[list[str], Counter]:
    records = _records(_decode(content))
    headers, _raw = _header(records)
    index = _column_index(headers, column)
    counts: Counter = Counter()
    for values, _raw in records:
        if _is_blank(values):
            continue
        code = values[index].strip().upper() if index < len(values) else ""
        counts[code] += 1
    return headers, counts


def country_code_counts(content: bytes, column: str) -> Counter:
    """Count data rows per country code (upper case) in ``column``."""

    return _country_codes(content, column)[1]


def check_country_file(file_obj: Any, column: str) -> None:
    """Raise CountryFileError unless the file can be split by ``column``."""

    _country_codes(read_file_bytes(file_obj), column)


def filter_country_rows(content: bytes, column: str, iso3: str) -> tuple[bytes, int]:
    """Keep the header and the rows whose ``column`` equals ``iso3``.

    The header and kept rows are copied exactly as they are in ``content``.
    """

    records = _records(_decode(content))
    headers, header_raw = _header(records)
    index = _column_index(headers, column)
    code = str(iso3 or "").strip().upper()
    kept = [
        raw
        for values, raw in records
        if not _is_blank(values)
        and index < len(values)
        and values[index].strip().upper() == code
    ]
    data = "".join((header_raw, *kept)).encode("utf-8")
    return (_BOM + data if content.startswith(_BOM) else data), len(kept)


def _safe_count(content: bytes) -> int | None:
    # Reporting only: content problems are reported by the file validation.
    try:
        return count_rows(content)
    except CountryFileError:
        return None


def find_override(owner: Any, country: Any):
    if owner is None or country is None or not getattr(owner, "pk", None):
        return None
    return owner.country_overrides.filter(country=country).first()


def parent_headers(parent: Any) -> list[str]:
    if hasattr(parent, "csv_file"):
        return read_csv_headers(parent.csv_file)
    return [str(column).strip() for column in (getattr(parent, "columns", None) or [])]


def missing_parent_columns(parent: Any, headers: list[str]) -> tuple[str, ...]:
    """The parent file's columns that are not in ``headers``."""

    present = set(headers)
    return tuple(
        column for column in parent_headers(parent) if column and column not in present
    )


def resolve_country_content(
    owner: Any,
    country: Any,
    read_base: Callable[[], bytes],
    read_override: Callable[[Any], bytes],
) -> CountryContent:
    """Return the bytes a survey for ``country`` gets for ``owner``'s file.

    ``owner`` is the ChoiceGroupFile or PulldataFile (or None for a file that is
    not managed per country). The read callables keep the callers' bounded
    storage reads and error reporting.
    """

    if owner is None or not getattr(owner, "is_country_specific", False):
        content = read_base()
        return CountryContent(
            content, STATUS_NOT_COUNTRY_SPECIFIC, _safe_count(content)
        )
    if country is None:
        content = read_base()
        return CountryContent(content, STATUS_GLOBAL, _safe_count(content))
    override = find_override(owner, country)
    if override is not None:
        content = read_override(override)
        headers, rows = _scan(content)
        try:
            missing = missing_parent_columns(owner, headers)
        except CountryFileError:
            # The parent's own file problems are reported where it is read.
            missing = ()
        return CountryContent(content, STATUS_OVERRIDE, rows, missing)
    content, rows = filter_country_rows(read_base(), owner.country_column, country.iso3)
    return CountryContent(
        content, STATUS_COUNTRY_ROWS if rows else STATUS_MISSING, rows
    )


def inspect_override_upload(parent: Any, upload: Any) -> int:
    """Check an override has the parent's columns and data; return its row count."""

    headers, rows = _scan(read_file_bytes(upload))
    missing = missing_parent_columns(parent, headers)
    if missing:
        raise CountryFileError(
            "The file must have the same columns as "
            f"{parent.export_filename}; missing: {', '.join(missing)}."
        )
    if not rows:
        raise CountryFileError("The file has no data rows.")
    return rows


def override_problem(override: Any, expected: list[str]) -> str:
    """Why ``override`` no longer fits a parent with ``expected`` columns."""

    try:
        present = set(read_csv_headers(override.file))
    except CountryFileError as exc:
        return str(exc)
    missing = [column for column in expected if column and column not in present]
    return f"Missing columns: {', '.join(missing)}" if missing else ""


@dataclass(frozen=True)
class CoverageRow:
    country: Any
    rows: int | None
    status: str
    override: Any = None
    # For an override: the parent columns it lacks, or why it can't be read.
    problem: str = ""


@dataclass(frozen=True)
class Coverage:
    rows: tuple
    unmatched_codes: tuple
    covered: int
    total: int
    from_file: int
    overrides: int
    missing: int
    error: str = ""
    outdated: int = 0


def build_coverage(owner: Any) -> Coverage:
    """Rows per active country for a country-specific file, for the CMS."""

    from countries.models import Country

    countries = list(Country.objects.filter(is_active=True).order_by("name"))
    overrides = {
        override.country_id: override
        for override in owner.country_overrides.select_related("country")
    }
    error = ""
    counts: Counter = Counter()
    headers: list[str] = []
    try:
        headers, counts = _country_codes(
            read_file_bytes(owner.get_file_field()), owner.country_column
        )
    except CountryFileError as exc:
        error = str(exc)

    rows = []
    for country in countries:
        override = overrides.get(country.pk)
        if override is not None:
            problem = override_problem(override, headers) if headers else ""
            rows.append(
                CoverageRow(
                    country, override.row_count, STATUS_OVERRIDE, override, problem
                )
            )
        elif counts.get(country.iso3.upper()):
            rows.append(
                CoverageRow(country, counts[country.iso3.upper()], STATUS_COUNTRY_ROWS)
            )
        else:
            rows.append(CoverageRow(country, 0, STATUS_MISSING))
    # Missing first, then overrides (out-of-date ones first), then the rest.
    order = {STATUS_MISSING: 0, STATUS_OVERRIDE: 1, STATUS_COUNTRY_ROWS: 2}
    rows.sort(key=lambda row: (order[row.status], not row.problem, row.country.name))
    known = {country.iso3.upper() for country in Country.objects.all()}
    unmatched = tuple(sorted(code for code in counts if code and code not in known))
    missing = sum(1 for row in rows if row.status == STATUS_MISSING)
    with_overrides = sum(1 for row in rows if row.status == STATUS_OVERRIDE)
    return Coverage(
        rows=tuple(rows),
        unmatched_codes=unmatched,
        covered=len(rows) - missing,
        total=len(rows),
        from_file=len(rows) - missing - with_overrides,
        overrides=with_overrides,
        missing=missing,
        error=error,
        outdated=sum(1 for row in rows if row.problem),
    )
