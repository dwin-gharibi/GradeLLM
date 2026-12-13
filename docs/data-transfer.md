# Workspace data transfers

Open **Imports and exports** (`/exports`), choose **Dataset** and select **Import** or **Export**. Start with learners and assignments, then import submissions and private scoreboards once their references exist. Use **Grades** for criterion corrections and **Reports** for per-run totals. Run and assignment report downloads remain available separately.

## Preview a batch

Download the **CSV template** or **JSON template**, replace the sample row and select the saved file under **Import file**. Choose **Preview import** and check the labels and row count. Select **Review and import**, verify the filename and destination, then choose **Confirm import**.

The import accepts a UTF-8 CSV with one header row or a JSON array of records. Send at most 200 records and 1 MiB of source content per batch. Single CSV fields are also subject to the CSV reader's field limit. When moving multiline text, JSON avoids spreadsheet conversion.

Send a JSON request to `POST /api/v1/exports/transfer/{dataset}/`. The `content` member is a string containing the original file. Omitting `apply` previews the file. A preview creates no records and reserves no identifiers.

```json
{
  "format": "csv",
  "content": "display_name,email\nAva Reed,ava@example.org\n",
  "apply": false
}
```

For the `learners` dataset, a successful preview returns this shape.

```json
{
  "valid": true,
  "count": 1,
  "applied": 0,
  "rows": [{"row": 1, "label": "Ava Reed"}],
  "errors": []
}
```

Check `valid` even on HTTP 200. Each error contains `row`, `field` and `message`. Row 1 denotes the first data record after the header. Row 0 denotes a file-level issue. Review the labels, correct errors and preview again. Submit the same content with `apply: true` to commit. The server validates again against current workspace data. A failed batch writes no records. A successful batch returns the number applied and the new record UUID in each row's `id`. For a grade correction this is the override UUID.

The server rejects unknown columns and duplicate records. Treat existing learners, assignments, submissions and boards as separate edits. An import never updates them in place. If a network interruption leaves the outcome uncertain, check the workspace before resubmitting.

## Choose columns

| Dataset | Required fields | Optional fields and rules |
| --- | --- | --- |
| `learners` | `display_name`, `email` | Use a unique email address. A learner record does not create a login or send an invitation. |
| `assignments` | `slug`, `title` | `description`, `instructions`, `default_rubric` as an existing workspace rubric UUID, `due_at` as an ISO date and time with a time zone, `late_penalty_per_day` as a fraction from 0 to 1. |
| `submissions` | `assignment` slug, `learner_email`, `external_ref`, and exactly one of `text` or `files` | Each email must match one learner. Use a distinct reference per submission. A plain answer becomes `answer.txt`. The server sets the submission time and allocates an attempt number. |
| `grades` | `run_id` UUID, `criterion` key, `points`, `reason` | Include `original_points` for a stale-score check. Exported `assignment`, `learner_email` and `max_points` are checked if supplied. Keep `released_at` blank. |
| `scoreboards` | `slug`, `title`, `assignments` | Use 1–64 distinct assignment slugs in an array or a semicolon-separated string. Optional `description`, `ranking` (`points`, `percentage`, `best_of`, `latest`) and `naming` (`display_name`, `handle`, `anonymous`). Imported boards are private, released-only and exclude held results. |

### Import a submission

Create an assignment with the slug `statistics` and the learner from the preview first. Save this example as the content of a JSON file.

```json
[
  {
    "assignment": "statistics",
    "learner_email": "ava@example.org",
    "external_ref": "statistics-001",
    "files": [
      {"path": "answer.md", "text": "The arithmetic mean is 5."},
      {"path": "data/values.csv", "text": "value\n3\n7\n"}
    ]
  }
]
```

Each submission accepts up to 16 nonempty UTF-8 text files of 120 KiB each, within deployment limits and the batch limit. Use unique relative paths and forward slashes. Avoid archives, absolute paths, parent traversal, ignored build directories and conflicting file or directory names. In CSV, serialize the file array as JSON in one properly quoted cell. Imports accept inline data only. They never retrieve URLs, execute files, start grading or send connector events. Start grading separately after checking the imported work.

With [MinIO or S3](minio.md) configured, confirming a submission import saves the original UTF-8 files in the private bucket and keeps their text in PostgreSQL. Previewing an import writes no objects. Earlier imports with no object key still load from the database.

### Correct scores

Download **Grades** first. Keep only the criteria to change, retain the original points and replace `points` with the intended value between zero and the criterion maximum. Give a specific reason of 8–2,000 characters for each change. One row may address each run and criterion pair.

Corrections require a completed or review-pending run with an existing, unreleased grade and a scored criterion. Preview flags optional criteria excluded from scoring in the `criterion` column. Remove those rows before applying the batch. Unchanged points, stale originals and released grades also block the batch. Each correction recalculates the grade and records the private reason in the staff audit trail. A reviewer decides when to release the updated grade. Imports do not affect judge calibration.

## Download a dataset

Use `GET /api/v1/exports/transfer/{dataset}/{format}/` with `csv`, `json` or `pdf`. For submissions, grades and reports, add an assignment filter such as `?assignment=statistics`. The download is a private attachment. Keep learner identities and unreleased results inside the authorized audience.

- CSV and JSON support up to 2,000 records. PDF summarizes up to 200 records. Exports over 8 MiB are rejected. Select a smaller assignment or use the existing assignment export workflow for larger reports.
- Spreadsheet-sensitive strings receive a leading apostrophe in CSV. JSON preserves literal text. Review these values before reimporting a CSV.
- Submission CSV and JSON downloads include up to 16 file paths. Reading inline text requires both `submission.read` and `run.override`. The `text` field is `null` for readers without grading access, potential credential files and unavailable or unsupported text. For anonymous assignments, submission downloads leave `learner_email` and `external_ref` blank and return an empty `files` list. The `file_count` still covers all files.
- Grade and report downloads in CSV, JSON and PDF leave `learner_email` blank for rows from anonymous assignments.
- Before importing a submission as new work, compare the list with `file_count`, supply the required text and identifiers, and remove `file_count`, `attempt` and `submitted_at`.
- Scoreboard downloads contain definitions without share links, tokens or participants. Check the assignment list and naming policy before sharing a new board.
- `reports` is export-only. It lists the run, assignment, learner email, run status, awarded and maximum points, percentage, letter and release time for each graded run.

## Permissions

Both preview and apply require the read permissions and the additional import permission. Own-work permissions do not grant bulk access. Workspace references, including rubric and run UUIDs, must resolve in the authenticated workspace.

| Dataset | Read permissions | Additional import permission |
| --- | --- | --- |
| Learners, submissions | `submission.read` | `submission.write` |
| Assignments | `rubric.read` | `rubric.write` |
| Grades | `run.read`, `submission.read` | `run.override` |
| Scoreboards | `run.read` | `rubric.write` |
| Reports | `run.read`, `submission.read` | Export only |
