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


if __name__ == "__main__":
    unittest.main()
