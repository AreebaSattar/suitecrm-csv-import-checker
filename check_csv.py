"""Check a CSV before importing it into SuiteCRM."""

import argparse
import csv
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from typing import Callable, Optional, TypedDict


VERSION = "0.4.0"
DEFAULT_EMAIL_COLUMN = "email1"
DELIMITERS = (",", ";")
EMAIL_PATTERN = re.compile(r"[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+")
ReportIssue = Callable[[Optional[int], str, str], None]


class ReportError(Exception):
    """The CSV report could not be written."""


class ImportProfile(TypedDict, total=False):
    required: list[str]
    email_column: str
    delimiter: str


def load_profile(path: Path) -> ImportProfile:
    with path.open(encoding="utf-8-sig") as source:
        settings = json.load(source)
    if not isinstance(settings, dict):
        raise ValueError("expected a JSON object")

    unknown = sorted(settings.keys() - ImportProfile.__annotations__.keys())
    if unknown:
        raise ValueError(f"unknown setting(s): {', '.join(unknown)}")

    profile: ImportProfile = {}
    if "required" in settings:
        required = settings["required"]
        if not isinstance(required, list) or any(
            not isinstance(name, str) or not name.strip() for name in required
        ):
            raise ValueError("'required' must be an array of nonblank column names")
        profile["required"] = [name.strip() for name in required]
    if "email_column" in settings:
        email = settings["email_column"]
        if not isinstance(email, str) or not email.strip():
            raise ValueError("'email_column' must be a nonblank column name")
        profile["email_column"] = email.strip()
    if "delimiter" in settings:
        delimiter = settings["delimiter"]
        if delimiter not in DELIMITERS:
            raise ValueError("'delimiter' must be ',' or ';'")
        profile["delimiter"] = delimiter
    return profile


def check_csv(
    path: Path,
    required: list[str],
    email_column: Optional[str],
    delimiter: str,
    report_issue: Optional[ReportIssue] = None,
    *,
    check_duplicate_emails: bool = False,
) -> int:
    with path.open(encoding="utf-8-sig", newline="") as source:
        rows = csv.reader(source, delimiter=delimiter, strict=True)
        header = [name.strip() for name in next(rows, [])]
        if not header or "" in header:
            print("Header: expected named columns on the first CSV row.", file=sys.stderr)
            if report_issue is not None:
                report_issue(1, "", "expected named columns on the first CSV row")
            return 1
        if len(set(header)) != len(header):
            print("Header: duplicate column names after trimming spaces.", file=sys.stderr)
            if report_issue is not None:
                report_issue(1, "", "duplicate column names after trimming spaces")
            return 1

        missing = [name for name in required if name not in header]
        if missing:
            print(f"Header: missing required columns: {', '.join(missing)}", file=sys.stderr)
            if report_issue is not None:
                for name in missing:
                    report_issue(1, name, "missing required column")
            return 1

        email_header = email_column if email_column is not None else DEFAULT_EMAIL_COLUMN
        if (email_column is not None or check_duplicate_emails) and email_header not in header:
            print(f"Header: missing configured email column: {email_header}", file=sys.stderr)
            if report_issue is not None:
                report_issue(1, email_header, "missing configured email column")
            return 1

        required_positions = [(name, header.index(name)) for name in required]
        email_position = header.index(email_header) if email_header in header else None
        first_email_lines: dict[str, int] = {}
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
                problems = [("", f"expected {len(header)} fields, found {len(values)}")]
            else:
                problems = [
                    (name, "required field is blank")
                    for name, position in required_positions
                    if not values[position].strip()
                ]
                if email_position is not None:
                    email = values[email_position].strip()
                    if email and not EMAIL_PATTERN.fullmatch(email):
                        problems.append((email_header, "invalid email format"))
                    elif email and check_duplicate_emails:
                        first_line = first_email_lines.setdefault(email.casefold(), line)
                        if first_line != line:
                            issue = f"duplicate email (first seen on line {first_line})"
                            problems.append((email_header, issue))

            if problems:
                invalid += 1
                for column, issue in problems:
                    problem = f"{issue}: {column}" if column else issue
                    print(f"Line {line}: {problem}", file=sys.stderr)
                    if report_issue is not None:
                        report_issue(line, column, issue)

    if records == 0:
        print("CSV contains a header but no data records.", file=sys.stderr)
        if report_issue is not None:
            report_issue(None, "", "CSV contains a header but no data records")
        return 1
    summary = f"Checked {records} record(s). {invalid} invalid."
    print(summary, file=sys.stderr if invalid else sys.stdout)
    return 1 if invalid else 0


def run_check(
    path, required, email_column, delimiter, report_issue=None, *, check_duplicate_emails=False
) -> int:
    try:
        return check_csv(
            path, required, email_column, delimiter, report_issue,
            check_duplicate_emails=check_duplicate_emails,
        )
    except (OSError, UnicodeError, csv.Error) as error:
        print(f"Could not read CSV: {error}", file=sys.stderr)
        return 2


def same_file(first: Path, second: Path) -> bool:
    return first.resolve() == second.resolve() or (
        first.exists() and second.exists() and first.samefile(second)
    )


def check_with_report(
    path, required, email_column, delimiter, report_path: Path, *, check_duplicate_emails=False
) -> int:
    if same_file(report_path, path):
        raise ReportError("the report path must differ from the input CSV")

    # Finish the report before replacing the destination so failures leave it intact.
    with TemporaryDirectory(dir=report_path.parent, prefix=".csv-report-") as directory:
        temporary = Path(directory) / "report.csv"
        with temporary.open("w", encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(("line", "column", "issue"))

            def report_issue(line: Optional[int], column: str, issue: str) -> None:
                try:
                    writer.writerow((line, column, issue))
                except (OSError, UnicodeError, csv.Error) as error:
                    raise ReportError(str(error)) from error

            result = run_check(
                path, required, email_column, delimiter, report_issue,
                check_duplicate_emails=check_duplicate_emails,
            )
        if result in (0, 1):
            temporary.replace(report_path)
    return result


def nonempty_column(value: str) -> str:
    name = value.strip()
    if not name:
        raise argparse.ArgumentTypeError("column name must not be blank")
    return name


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    parser.add_argument("csv_file", type=Path, help="path to a UTF-8 CSV file")
    parser.add_argument("--profile", type=Path, help="load reusable import settings from a JSON file")
    parser.add_argument(
        "--required", action="append", type=nonempty_column, metavar="COLUMN",
        help="required column, repeat as needed. Replaces the profile list or default last_name",
    )
    parser.add_argument(
        "--email-column", type=nonempty_column, metavar="COLUMN",
        help=f"check nonblank email values in this column and require its header "
        f"(default without a profile setting: check {DEFAULT_EMAIL_COLUMN} if present)",
    )
    parser.add_argument(
        "--delimiter", choices=DELIMITERS, help="CSV separator (default without a profile: comma)",
    )
    parser.add_argument(
        "--check-duplicate-emails", action="store_true",
        help=f"flag repeated email addresses within this CSV (default column: {DEFAULT_EMAIL_COLUMN})",
    )
    parser.add_argument("--report", type=Path, help="write a CSV validation report to this path")
    args = parser.parse_args()
    try:
        profile = load_profile(args.profile) if args.profile is not None else {}
    except (OSError, ValueError) as error:
        print(f"Could not load import profile: {error}", file=sys.stderr)
        return 2

    required = list(dict.fromkeys(args.required or profile.get("required", ["last_name"])))
    email_column = args.email_column or profile.get("email_column")
    delimiter = args.delimiter or profile.get("delimiter", ",")

    if args.report is None:
        return run_check(
            args.csv_file, required, email_column, delimiter,
            check_duplicate_emails=args.check_duplicate_emails,
        )

    try:
        if args.profile is not None and same_file(args.report, args.profile):
            raise ReportError("the report path must differ from the import profile")
        return check_with_report(
            args.csv_file, required, email_column, delimiter, args.report,
            check_duplicate_emails=args.check_duplicate_emails,
        )
    except (ReportError, OSError, UnicodeError, csv.Error, RuntimeError) as error:
        print(f"Could not write CSV report: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
