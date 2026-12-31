# SuiteCRM CSV Import Checker

Version 0.4.0 is a Python command-line tool for checking a CSV before a SuiteCRM import. It reports missing required headers, empty required fields, and obvious email format errors, and can optionally flag repeated emails. It runs locally and reads the input CSV without changing it.

## Quick start

Use Python 3.9 or newer. The checker uses the standard library and runs from the repository folder. On Windows, use `py` in place of `python` if needed.

```sh
python check_csv.py samples/contacts-valid.csv
python check_csv.py samples/contacts-invalid.csv
```

The valid sample prints `Checked 2 record(s). 0 invalid.` and exits with code `0`. The invalid sample prints the following and exits with code `1`.

```text
Line 3: required field is blank: last_name
Line 4: invalid email format: email1
Checked 3 record(s). 2 invalid.
```

Both sample files use fictional contacts.

## Check your own CSV

The defaults require a `last_name` column and check `email1` when it exists. If you pass `--email-column`, the checker reports a header error and exits with code `1` when that named column is missing. Blank email values are allowed unless you also require the column with `--required`. Match the options to the headers in your CSV and the required fields configured in your SuiteCRM module. Each `--required` adds to your custom list, which replaces the default.

```sh
python check_csv.py contacts.csv --required "Last Name" --required "Email Address" --email-column "Email Address"
python check_csv.py cases.csv --required subject --required status
python check_csv.py contacts-eu.csv --delimiter ";"
```

Headers are case-sensitive. The checker trims surrounding spaces from header names and ignores surrounding spaces when checking values. It accepts UTF-8 with or without a BOM, quoted fields (including multiline values), and comma or semicolon separators. It skips empty physical lines and reports the starting line of each invalid record, counting the header as line 1. Rows with a different number of fields than the header are rejected. Email validation is a basic format check.

| Exit code | Meaning |
| --- | --- |
| `0` | All records passed |
| `1` | Header or data validation failed, or there were no data records |
| `2` | Invalid arguments or profile, unreadable input, invalid UTF-8, a CSV parsing error, or a report write error |

The checker works offline using the column rules you pass in. Run SuiteCRM's import checks as well for instance-specific rules such as field mapping, dropdown values, duplicates, and custom validation.

## Reuse import settings with a profile

Use `--profile` to load the same settings for each import. Copy an example and edit the column names to match your CSV headers and SuiteCRM configuration.

```sh
python check_csv.py samples/contacts-valid.csv --profile contacts.profile.json
python check_csv.py cases.csv --profile cases.profile.json --report errors.csv
```

The Contacts example requires `last_name` and expects an `email1` column. Blank email values are allowed. The Cases example expects `name` and `status`. Save this as `cases.csv` to try it:

```csv
name,status
Import question,New
```

Profiles are UTF-8 JSON objects with these optional keys:

| Key | Value |
| --- | --- |
| `required` | Array of required header names. Use `[]` for no required columns. |
| `email_column` | Header to check for email format. The named header must exist. |
| `delimiter` | `","` or `";"` |

The CLI flags `--required`, `--email-column`, and `--delimiter` override the matching profile setting. If you supply any `--required` flags, they replace the full list from the profile. Unset options use the built-in defaults. `--report` can be used with any profile and must point to a different file.

## Check for duplicate emails

Use `--check-duplicate-emails` to flag repeated addresses within the input CSV.

```sh
python check_csv.py contacts.csv --profile contacts.profile.json --check-duplicate-emails --report errors.csv
```

The checker compares valid email values without regard to case or surrounding spaces. It flags each later occurrence, gives the starting line of the first occurrence, and exits with code `1`. Blank emails and malformed emails are excluded from duplicate matching. Other validation rules still apply.

The check uses `--email-column`, the profile's `email_column`, or `email1` by default. The selected header must be present when duplicate checking is enabled. The check only compares rows in the supplied CSV. SuiteCRM handles matches against existing CRM records separately.

## Export errors to CSV

Use `--report` to save the validation results for filtering in Excel or another spreadsheet app.

```sh
python check_csv.py samples/contacts-invalid.csv --report errors.csv
```

```csv
line,column,issue
3,last_name,required field is blank
4,email1,invalid email format
```

The report uses UTF-8, a comma delimiter, and one row per error. Header errors use line `1`. Row-wide errors leave `column` blank, and a file with a header but no records leaves both `line` and `column` blank. A passing CSV produces a header-only report.

Validation prints the same terminal output and returns the same exit code with or without `--report`. A completed report replaces an existing file at the specified path. Choose a path different from your input CSV. Read, parse, or write failures leave any existing report intact.

## Run the tests

Run the CLI tests from the repository folder. They use the included samples and temporary CSVs.

```sh
python -m unittest -v
```
