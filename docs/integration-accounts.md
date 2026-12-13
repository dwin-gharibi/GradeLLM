# Connect a platform account

A **connector** describes what GradeLLM can import or send. A **connection** is one workspace's saved account, its assignment choices and its event subscriptions. Create a separate connection for each course or grading destination.

## Set up a connection

1. Open **Integrations** at `/integrations` with `integration.manage`. Use a practice course and a test learner for the first check.
2. Select the platform. Look up the installed fields at `GET /api/v1/connectors/` if you use the API. Place every field named by `secret_config` in `credentials`, even when it also appears in `required_config`. Put the remaining required fields in `config`.
3. For imports, map each remote assignment reference to a workspace assignment, or choose a default. Disable **Grade on import** with `config.auto_evaluate: false` to inspect the first submissions before grading.
4. For outbound delivery, choose events and limit `config.delivery_assignments` to the intended local assignment UUIDs. An empty list allows every assignment on ordinary destinations. LTI uses one assignment per line item.
5. Save and test. A source probe can contact the platform and report mapped, unchanged and unmapped work. Mapped includes unchanged items. The conversational Telegram bot verifies its identity without reading the inbox. A destination-only probe checks local configuration and sends nothing.
6. Sync a source, or release a practice grade to test delivery. Check the destination as well as the connection's activity. A successful configuration probe cannot establish that the remote platform accepts writes.

The API creates connections at `POST /api/v1/connections/`. Use `PATCH /api/v1/connections/{id}/` for changes. Write-only credentials are merged by key. Omit an existing key to retain it and replace it before revoking an old credential. Keep real values out of examples, shell history and support tickets.

## Send released scores to LTI 1.3

A gradebook column has its own Assignment and Grade Services (AGS) line-item URL. Ask the platform administrator for that URL, the OAuth token URL, the registered client ID and the key ID. The platform must trust your RSA public key and permit the AGS score scope. Keep the matching private key in the connection's credential field.

Use `GET /api/v1/assignments/` and `GET /api/v1/learners/` to look up workspace UUIDs. Match each learner to the user ID supplied by the LTI platform for this deployment. Verify the roster with the course owner before subscribing. Email addresses and display names can change.

This sample request body uses fictional identifiers and a placeholder for the PEM. In JSON, encode line breaks within the PEM as `\n`.

```json
{
  "connector": "lti_ags",
  "label": "Inventory lab · score column",
  "is_active": false,
  "config": {
    "client_id": "course-tool",
    "token_url": "https://lms.example.org/oauth/token",
    "lineitem_url": "https://lms.example.org/contexts/4/lineitems/7",
    "delivery_assignments": ["02b86377-63aa-4959-b518-52651de641fd"],
    "learner_map": {
      "45ca724b-b1d2-4108-a65e-bbc50fa446ec": "platform-user-734"
    }
  },
  "credentials": {
    "private_key": "<RSA private key in PEM format>",
    "key_id": "course-signing-key"
  },
  "subscribed_events": ["grade.released"]
}
```

- Keep the line-item URL as supplied. GradeLLM adds the scores path and retains query parameters. Set `key_id` to match the platform registration. The default is `gradellm`.
- Each subscribed connection needs exactly one local assignment and at least one learner mapping. Local UUIDs must belong to the workspace. Use each remote user ID once, with 1–255 printable characters and no surrounding whitespace.
- Managers can read the saved map. A patch to `config.learner_map` replaces the entire map. Include all learners who should continue receiving scores.
- Review the saved connection, then activate it with `{"is_active": true}`. Release a practice grade for a mapped learner. Check that the intended column shows the awarded and maximum points.
- GradeLLM resolves the released grade and learner from the saved run. Unreleased grades, unmapped learners and other assignments produce no LTI request. Activating a connection does not replay earlier releases.

## Configure common sources

| Platform | Where to put each value | First check |
| --- | --- | --- |
| Canvas | `config.base_url`, `config.course_id`, `config.assignment_id`, `credentials.access_token` | Use the remote assignment ID for the source. Map that ID to the local assignment. |
| Moodle | `config.base_url`, `config.course_id`, `config.assignment_id`, `credentials.token` | A missing assignment ID stops the sync and preserves the previous cursor. |
| Google Classroom | `config.course_id` and `config.coursework_id` | Verify the account can read a turned-in attachment. |
| Google Drive | `config.folder_id` | Choose a default workspace assignment for files from this folder. |
| Telegram | `credentials.bot_token` and, for webhooks, `credentials.webhook_secret` | For a fixed notification chat, set `config.notify_chat_id`. Check chat membership before sending grade events. |

Moodle grade delivery uses the attempt number saved in the signed import, including attempt zero. If an older import lacks a valid attempt number, GradeLLM skips delivery. Check the learner's attempt in Moodle before entering the grade there.

For Canvas and Google Classroom, sync before releasing a grade. If GradeLLM has already imported newer work for the same Canvas learner and assignment or Classroom submission through that connection, releasing an earlier attempt leaves the remote grade unchanged. Other subscribed destinations still receive the release.

Google Classroom imports use the latest `TURNED_IN` event in the [submission history](https://developers.google.com/workspace/classroom/reference/rest/v1/courses.courseWork.studentSubmissions#StateHistory). A grade change alone does not start another run. With no usable history, GradeLLM detects changes to the submitted files but cannot distinguish another turn-in of identical files.

For both Google connectors, use an access token or supply `credentials.refresh_token`, `credentials.client_id` and `credentials.client_secret` together. A probe can use a refreshed token without changing the stored one. A normal sync can persist the refreshed token.

For `telegram_bot`, a learner's linked chat takes priority over the fallback notification chat. For `telegram`, regular notifications need the configured destination chat. Use a private test chat first. When using webhook delivery, register the connection's webhook URL and matching secret with Telegram.

## Diagnose missing imports or scores

- **Attachment download failed** — Brightspace, Canvas, Google Classroom, Juniora, Moodle and Schoology stop the sync before importing partial work. Check access to the file and retry **Sync now**. The failed sync keeps the previous cursor.
- **No imports** — Call `POST /api/v1/connections/{id}/test/`. Compare the returned remote references with the assignment map before running `POST /api/v1/connections/{id}/sync/`. A queued task is not proof that submissions arrived.
- **No delivery attempt** — Check that the connection is active, the workspace allows the connector and event, and the assignment is in scope. For LTI, also check the local learner UUID, released run and roster. For a source gradebook such as Canvas, the result returns to the connection that imported that submission.
- **Delivery failed** — Inspect `GET /api/v1/connections/{id}/activity/`. Check the platform's account permissions, key registration and destination URL. Pause the connection before changing a destination or correcting a roster.

See [Integration architecture](integrations.md) for connector internals.
