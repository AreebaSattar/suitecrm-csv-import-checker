"""Check a CSV before importing it into SuiteCRM."""

import argparse
import csv
from pathlib import Path
import re
import sys
from typing import Optional


VERSION = "0.1.1"
DEFAULT_EMAIL_COLUMN = "email1"
EMAIL_PATTERN = re.compile(r"[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+")


def check_csv(
    path: Path, required: list[str], email_column: Optional[str], delimiter: str
) -> int:
    with path.open(encoding="utf-8-sig", newline="") as source:
        rows = csv.reader(source, delimiter=delimiter, strict=True)
        header = [name.strip() for name in next(rows, [])]
        if not header or "" in header:
            print("Header: expected named columns on the first CSV row.", file=sys.stderr)
            return 1
        if len(set(header)) != len(header):
            print("Header: duplicate column names after trimming spaces.", file=sys.stderr)
            return 1

        missing = [name for name in required if name not in header]
        if missing:
            print(f"Header: missing required columns: {', '.join(missing)}", file=sys.stderr)
            return 1

        if email_column is not None and email_column not in header:
            print(f"Header: missing configured email column: {email_column}", file=sys.stderr)
            return 1

        required_positions = [(name, header.index(name)) for name in required]
        email_header = email_column if email_column is not None else DEFAULT_EMAIL_COLUMN
        email_position = header.index(email_header) if email_header in header else None
        records = 0
        invalid = 0

        while True:
            line = rows.line_num + 1
            values = next(rows, None)
            if values is None:
                break
            if not values:
                continue

            records += 1
            if len(values) != len(header):
                problems = [f"expected {len(header)} fields, found {len(values)}"]
            else:
                problems = [
                    f"required field is blank: {name}"
                    for name, position in required_positions
                    if not values[position].strip()
                ]
                if email_position is not None:
                    email = values[email_position].strip()
                    if email and not EMAIL_PATTERN.fullmatch(email):
                        problems.append(f"invalid email format: {email_header}")

            if problems:
                invalid += 1
                for problem in problems:
                    print(f"Line {line}: {problem}", file=sys.stderr)

    if records == 0:
        print("CSV contains a header but no data records.", file=sys.stderr)
        return 1
    summary = f"Checked {records} record(s). {invalid} invalid."
    print(summary, file=sys.stderr if invalid else sys.stdout)
    return 1 if invalid else 0


def nonempty_column(value: str) -> str:
    name = value.strip()
    if not name:
        raise argparse.ArgumentTypeError("column name must not be blank")
    return name


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    parser.add_argument("csv_file", type=Path, help="path to a UTF-8 CSV file")
    parser.add_argument(
        "--required", action="append", type=nonempty_column, metavar="COLUMN",
        help="required column, repeat as needed. Replaces the default: last_name",
    )
    parser.add_argument(
        "--email-column", type=nonempty_column, metavar="COLUMN",
        help=f"check nonblank email values in this column and require its header "
        f"(if omitted, check {DEFAULT_EMAIL_COLUMN} only when present)",
    )
    parser.add_argument(
        "--delimiter", choices=[",", ";"], default=",", help="CSV separator (default: comma)",
    )
    args = parser.parse_args()
    required = list(dict.fromkeys(args.required or ["last_name"]))

    try:
        return check_csv(args.csv_file, required, args.email_column, args.delimiter)
    except (OSError, UnicodeError, csv.Error) as error:
        print(f"Could not read CSV: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
