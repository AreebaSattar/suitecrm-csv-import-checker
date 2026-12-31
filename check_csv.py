"""Check a CSV before importing it into SuiteCRM."""

import argparse
import csv
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from typing import Callable, Optional


VERSION = "0.2.0"
DEFAULT_EMAIL_COLUMN = "email1"
EMAIL_PATTERN = re.compile(r"[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+")
ReportIssue = Callable[[Optional[int], str, str], None]


class ReportError(Exception):
    """The CSV report could not be written."""


def check_csv(
    path: Path,
    required: list[str],
    email_column: Optional[str],
    delimiter: str,
    report_issue: Optional[ReportIssue] = None,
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

        if email_column is not None and email_column not in header:
            print(f"Header: missing configured email column: {email_column}", file=sys.stderr)
            if report_issue is not None:
                report_issue(1, email_column, "missing configured email column")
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


def run_check(path, required, email_column, delimiter, report_issue=None) -> int:
    try:
        return check_csv(path, required, email_column, delimiter, report_issue)
    except (OSError, UnicodeError, csv.Error) as error:
        print(f"Could not read CSV: {error}", file=sys.stderr)
        return 2


def check_with_report(path, required, email_column, delimiter, report_path: Path) -> int:
    if report_path.resolve() == path.resolve() or (
        path.exists() and report_path.exists() and path.samefile(report_path)
    ):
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

            result = run_check(path, required, email_column, delimiter, report_issue)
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
    parser.add_argument("--report", type=Path, help="write a CSV validation report to this path")
    args = parser.parse_args()
    required = list(dict.fromkeys(args.required or ["last_name"]))

    if args.report is None:
        return run_check(args.csv_file, required, args.email_column, args.delimiter)

    try:
        return check_with_report(args.csv_file, required, args.email_column, args.delimiter, args.report)
    except (ReportError, OSError, UnicodeError, csv.Error, RuntimeError) as error:
        print(f"Could not write CSV report: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
