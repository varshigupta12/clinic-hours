# Clinic Hours

A single-owner Streamlit app for Ontario clinic work, employment income, expenses and monthly invoices. Amounts use CAD and calendar dates use Toronto time.

## Run on your computer

From the repository root with Python 3.12 and [uv](https://docs.astral.sh/uv/) installed, run `uv run --locked python launch.py`. With an existing environment you can run `.venv/bin/python launch.py` directly on Linux or macOS. The launcher serves [Clinic Hours](http://127.0.0.1:8501), applies database migrations and checks for invoice drafts every hour. Stop it with Ctrl+C.

Local mode is for one trusted computer. It binds to the loopback interface and has no sign-in. Anyone able to access that interface can read the records. Keep the server private. For phone access see [Hosted setup](system-design/hosting.md).

## Walkthrough

1. **Settings** — Fill in the business name, contact information and payment instructions. Add a clinic or employer, or add one from the Home dropdown. Each clinic can have a default rate, payment terms, billing address and GST/HST rate. The default rate for tax is zero until you set it. Check whether it applies to your services before issuing a document.
2. **Home** — Choose a clinic, enter time and check the amount. The microphone button **Add hours** opens the recorder. Try “I worked seven and a half hours at Maple Clinic yesterday at sixty dollars an hour.” Stop recording and choose **Fill in details**. Review all fields and press **Save shift**. A rate change affects future suggestions. Each recorded shift has its own rate.
3. **Employee pay** — Enter gross biweekly or monthly pay by pay date. Review the actual pay period. Enter hours separately if known. A confirmed year-end amount replaces that employer’s pay in annual totals and keeps individual entries. Zero annual hours keeps detailed hours. The app groups employee hours by pay date. Use a year-end hours total for calendar-year corrections.
4. **Hours History** — Filter and export records, correct mistakes and review the change log. **Invoices** lists drafts for completed months. Add the clinic billing address and your business name before finalizing. Download the PDF, then mark the invoice paid when applicable. A corrected invoice replaces the previous total. Check amounts already paid manually before issuing a replacement. No invoices are emailed.
5. **Expenses** — Choose a category, enter the business-use percentage, and attach a JPEG, PNG or HEIC receipt up to 10 MB. Flag uncertain expenses for review to keep them out of net income. Entries are organized by the purchase date.
6. **Taxes** — Select a year to download a summary and optional receipt archive. The entries sheet is raw history. Use the summary sheet for annual totals to avoid double counting pay and T4 income. This app does not determine deductibility or tax owed.
7. **Insights** — Compare hours, rates, monthly activity and expenses. Monthly charts use detailed pay entries and avoid allocating annual-only income to an arbitrary month.

## Privacy and operations

- Speech recognition runs on the machine hosting Streamlit. The English model downloads on first use (about 140 MB). Set `WHISPER_MODEL` to a local model directory for offline operation. The parser recognizes common phrases, including yesterday, named weekdays, explicit AM/PM ranges, unpaid breaks and multiple clinic shifts. Check names, amounts and dates. Speech recognition can make mistakes.
- The app does not write audio or transcripts to the database. Streamlit may hold input in session memory during review. Do not include patient information.
- Local data lives under `data/` or `CLINIC_DATA`. Back up the entire directory with the launcher stopped. To restore, close the launcher, restore a matching database and objects directory, then relaunch. Exports are reports and cannot restore the app.
- Removal retains financial history and original receipt objects for audit. Keep backups and exported files private.
- The launcher catches up missed months on restart. A separate worker is available for always-on installations. Run `uv run python -m clinic_hours.invoicing` for an immediate check.

## Development

Use `uv sync --locked` and run the checks below from this directory.

```sh
uv run ruff format --check .
uv run ruff check .
uv run pyright
uv run pytest --cov=clinic_hours
uv run playwright install chromium
uv run python tests/browser_walkthrough.py
```

[System design](system-design/README.md) and the original architecture diagram live only in this repository.

The [GitHub Actions workflow](ci/checks.yml) is provided as a template. To activate it with a GitHub account authorized to manage workflows, move it to `.github/workflows/checks.yml` and commit the change. The same quality checks are available locally using the commands above.
