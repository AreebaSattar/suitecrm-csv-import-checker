import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent


class CsvCheckerTests(unittest.TestCase):
    def run_checker(self, csv_path, *options):
        return subprocess.run(
            [sys.executable, str(PROJECT_ROOT / "check_csv.py"), str(csv_path), *options],
            capture_output=True,
            text=True,
            check=False,
        )

    def check_text(self, contents, *options):
        with tempfile.TemporaryDirectory() as directory:
            csv_path = Path(directory) / "contacts.csv"
            csv_path.write_text(contents, encoding="utf-8")
            return self.run_checker(csv_path, *options)

    def read_report(self, path):
        with path.open(encoding="utf-8", newline="") as report:
            return list(csv.reader(report))

    def test_valid_contacts_sample(self):
        result = self.run_checker(PROJECT_ROOT / "samples" / "contacts-valid.csv")
        self.assertEqual(result.returncode, 0)
        self.assertIn("Checked 2 record(s). 0 invalid.", result.stdout)

    def test_invalid_contacts_sample_reports_both_rows(self):
        result = self.run_checker(PROJECT_ROOT / "samples" / "contacts-invalid.csv")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Line 3: required field is blank: last_name", result.stderr)
        self.assertIn("Line 4: invalid email format: email1", result.stderr)

    def test_default_email_header_may_be_absent(self):
        result = self.check_text("last_name\nKhan\n")
        self.assertEqual(result.returncode, 0)

    def test_missing_explicit_email_header_does_not_fall_back_to_email1(self):
        result = self.check_text(
            "last_name,email1\nKhan,sara@example.com\n", "--email-column", "Email Address"
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("Header: missing configured email column: Email Address", result.stderr)

    def test_explicit_email1_header_must_exist(self):
        result = self.check_text("last_name\nKhan\n", "--email-column", "email1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Header: missing configured email column: email1", result.stderr)

    def test_explicit_email_column_checks_the_selected_values(self):
        result = self.check_text(
            "last_name,Email Address\nKhan,invalid\n", "--email-column", "Email Address"
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("Line 2: invalid email format: Email Address", result.stderr)

    def test_explicit_email_column_allows_blanks_unless_required(self):
        contents = "last_name,Email Address\nKhan,\n"
        optional = self.check_text(contents, "--email-column", "Email Address")
        required = self.check_text(
            contents, "--email-column", "Email Address", "--required", "Email Address"
        )
        self.assertEqual(optional.returncode, 0)
        self.assertEqual(required.returncode, 1)
        self.assertIn("Line 2: required field is blank: Email Address", required.stderr)

    def test_invalid_sample_exports_errors_and_preserves_terminal_output(self):
        sample = PROJECT_ROOT / "samples" / "contacts-invalid.csv"
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "errors.csv"
            original = self.run_checker(sample)
            result = self.run_checker(sample, "--report", str(report))
            self.assertEqual((result.returncode, result.stdout, result.stderr),
                             (original.returncode, original.stdout, original.stderr))
            self.assertEqual(self.read_report(report), [
                ["line", "column", "issue"],
                ["3", "last_name", "required field is blank"],
                ["4", "email1", "invalid email format"],
            ])

    def test_valid_sample_replaces_report_with_headers_only(self):
        sample = PROJECT_ROOT / "samples" / "contacts-valid.csv"
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "clean.csv"
            report.write_text("old report", encoding="utf-8")
            result = self.run_checker(sample, "--report", str(report))
            self.assertEqual(result.returncode, 0)
            self.assertEqual(self.read_report(report), [["line", "column", "issue"]])

    def test_report_lists_each_error_and_handles_multiline_and_short_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            sample = Path(directory) / "input.csv"
            report = Path(directory) / "errors.csv"
            sample.write_text('last_name,email1,notes\n,invalid,"first\nsecond"\nKhan\n',
                              encoding="utf-8")
            result = self.run_checker(sample, "--report", str(report))
            self.assertEqual(result.returncode, 1)
            self.assertEqual(self.read_report(report)[1:], [
                ["2", "last_name", "required field is blank"],
                ["2", "email1", "invalid email format"],
                ["4", "", "expected 3 fields, found 1"],
            ])

    def test_report_lists_missing_required_headers_individually(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "errors.csv"
            result = self.check_text("notes\nExample\n", "--required", "first_name",
                                     "--required", "last_name", "--report", str(report))
            self.assertEqual(result.returncode, 1)
            self.assertEqual(self.read_report(report)[1:], [
                ["1", "first_name", "missing required column"],
                ["1", "last_name", "missing required column"],
            ])

    def test_report_is_opt_in_and_cannot_overwrite_input(self):
        with tempfile.TemporaryDirectory() as directory:
            sample = Path(directory) / "input.csv"
            original = b"last_name,email1\nKhan,invalid\n"
            sample.write_bytes(original)
            self.assertEqual(self.run_checker(sample).returncode, 1)
            self.assertEqual(list(Path(directory).iterdir()), [sample])
            result = self.run_checker(sample, "--report", str(sample))
            self.assertEqual(result.returncode, 2)
            self.assertIn("the report path must differ from the input CSV", result.stderr)
            self.assertEqual(sample.read_bytes(), original)

    def test_malformed_csv_keeps_existing_report(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "errors.csv"
            report.write_bytes(b"previous report")
            result = self.check_text('last_name\n"unclosed\n', "--report", str(report))
            self.assertEqual(result.returncode, 2)
            self.assertIn("Could not read CSV:", result.stderr)
            self.assertEqual(report.read_bytes(), b"previous report")

    def test_unwritable_report_destination_returns_exit_two(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "missing" / "errors.csv"
            result = self.check_text("last_name\nKhan\n", "--report", str(report))
            self.assertEqual(result.returncode, 2)
            self.assertIn("Could not write CSV report:", result.stderr)
            self.assertFalse(report.exists())

    def test_contacts_profile_checks_sample_and_requires_email_header(self):
        profile = PROJECT_ROOT / "contacts.profile.json"
        valid = self.run_checker(PROJECT_ROOT / "samples" / "contacts-valid.csv",
                                 "--profile", str(profile))
        missing = self.check_text("last_name\nKhan\n", "--profile", str(profile))
        self.assertEqual(valid.returncode, 0)
        self.assertEqual(missing.returncode, 1)
        self.assertIn("missing configured email column: email1", missing.stderr)

    def test_cases_profile_checks_required_fields_and_exports_errors(self):
        profile = PROJECT_ROOT / "cases.profile.json"
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "errors.csv"
            valid = self.check_text("name,status\nImport question,New\n", "--profile", str(profile))
            invalid = self.check_text("name,status\nImport question,\n", "--profile", str(profile),
                                      "--report", str(report))
            self.assertEqual(valid.returncode, 0)
            self.assertEqual(invalid.returncode, 1)
            self.assertEqual(self.read_report(report)[1:], [["2", "status", "required field is blank"]])

    def test_cli_flags_override_each_profile_setting(self):
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory) / "custom.json"
            profile.write_text(json.dumps({"required": ["subject"], "email_column": "mail",
                                           "delimiter": ";"}), encoding="utf-8")
            base = self.check_text("subject;mail\nExample;person@example.com\n",
                                   "--profile", str(profile))
            override = self.check_text(
                "name,status,email1\nExample,New,person@example.com\n", "--profile", str(profile),
                "--required", "name", "--required", "status", "--email-column", "email1",
                "--delimiter", ",",
            )
            self.assertEqual(base.returncode, 0)
            self.assertEqual(override.returncode, 0)

    def test_profile_accepts_an_empty_required_list(self):
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory) / "custom.json"
            profile.write_text('{"required": []}', encoding="utf-8")
            result = self.check_text("notes\nHello\n", "--profile", str(profile))
            self.assertEqual(result.returncode, 0)

    def test_invalid_profiles_return_configuration_error(self):
        invalid_profiles = (
            ('{"required":', "Expecting value"),
            ('[]', "expected a JSON object"),
            ('{"fields": []}', "unknown setting(s): fields"),
            ('{"required": [" "]}', "'required' must be an array of nonblank column names"),
            ('{"required": "name"}', "'required' must be an array of nonblank column names"),
            ('{"email_column": 3}', "'email_column' must be a nonblank column name"),
            ('{"delimiter": "|"}', "'delimiter' must be ',' or ';'"),
        )
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory) / "bad.json"
            for contents, diagnostic in invalid_profiles:
                with self.subTest(contents=contents):
                    profile.write_text(contents, encoding="utf-8")
                    result = self.check_text("last_name\nKhan\n", "--profile", str(profile))
                    self.assertEqual(result.returncode, 2)
                    self.assertIn("Could not load import profile:", result.stderr)
                    self.assertIn(diagnostic, result.stderr)
            missing = self.check_text("last_name\nKhan\n", "--profile", str(profile.with_name("missing.json")))
            self.assertEqual(missing.returncode, 2)
            self.assertIn("Could not load import profile:", missing.stderr)

    def test_report_cannot_overwrite_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory) / "custom.json"
            original = b'{"required": ["last_name"]}'
            profile.write_bytes(original)
            result = self.check_text("last_name\nKhan\n", "--profile", str(profile),
                                     "--report", str(profile))
            self.assertEqual(result.returncode, 2)
            self.assertIn("the report path must differ from the import profile", result.stderr)
            self.assertEqual(profile.read_bytes(), original)

    def test_duplicate_emails_are_ignored_without_the_flag(self):
        result = self.check_text("last_name,email1\nKhan,a@example.com\nAli,a@example.com\n")
        self.assertEqual(result.returncode, 0)
        self.assertIn("Checked 2 record(s). 0 invalid.", result.stdout)

    def test_later_duplicates_reference_the_first_line_ignoring_case_and_spaces(self):
        result = self.check_text(
            "last_name,email1\nKhan, A@Example.com \nAli,b@example.com\n"
            "Malik,a@example.com\nHassan,A@EXAMPLE.COM\n",
            "--check-duplicate-emails",
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr.splitlines(), [
            "Line 4: duplicate email (first seen on line 2): email1",
            "Line 5: duplicate email (first seen on line 2): email1",
            "Checked 4 record(s). 2 invalid.",
        ])

    def test_duplicate_check_skips_blank_emails_and_preserves_format_errors(self):
        result = self.check_text(
            "last_name,email1\nKhan,\nAli, \nMalik,not-an-email\nHassan,not-an-email\n",
            "--check-duplicate-emails",
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr.splitlines(), [
            "Line 4: invalid email format: email1",
            "Line 5: invalid email format: email1",
            "Checked 4 record(s). 2 invalid.",
        ])

    def test_duplicate_check_passes_when_emails_are_distinct(self):
        result = self.check_text(
            "last_name,email1\nKhan,a@example.com\nAli,b@example.com\n",
            "--check-duplicate-emails",
        )
        self.assertEqual(result.returncode, 0)

    def test_duplicate_check_requires_default_email_header(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "errors.csv"
            result = self.check_text("last_name\nKhan\n", "--check-duplicate-emails",
                                     "--report", str(report))
            self.assertEqual(result.returncode, 1)
            self.assertIn("Header: missing configured email column: email1", result.stderr)
            self.assertEqual(self.read_report(report)[1:], [
                ["1", "email1", "missing configured email column"],
            ])

    def test_duplicate_report_uses_profile_column_and_physical_line_numbers(self):
        contents = ('last_name,Primary Email,notes\nKhan,a@example.com,"first\nsecond"\n'
                    'Ali,A@EXAMPLE.COM,next\n')
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory) / "custom.json"
            profile.write_text('{"email_column": "Primary Email"}', encoding="utf-8")
            report = Path(directory) / "errors.csv"
            result = self.check_text(contents, "--profile", str(profile),
                                     "--check-duplicate-emails", "--report", str(report))
            self.assertEqual(result.returncode, 1)
            self.assertIn("Line 4: duplicate email (first seen on line 2): Primary Email", result.stderr)
            self.assertEqual(self.read_report(report)[1:], [
                ["4", "Primary Email", "duplicate email (first seen on line 2)"],
            ])


if __name__ == "__main__":
    unittest.main()
