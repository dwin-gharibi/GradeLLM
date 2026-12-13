# Integrations Guide

You can collect answers from several systems and deliver results to several
destinations in the same workspace. A **source** reads work. A **destination**
receives events. Some course and repository connectors do both.

![Import, result delivery and push notifications](assets/screenshots/integration-routes.jpg)

## Collect work

| Where the work is now | Where to start |
| --- | --- |
| Text, code or files on your device | **Grade work** for a recorded attempt or **Judge anything** for a quick assessment |
| A course, repository or cloud folder | **Integrations**, then **Import submissions**. Filter for Canvas, Moodle, GitHub, GitLab, Google Drive or S3. |
| Your own application | Open **Submit answers from your own app**. Choose a local assignment and copy the example JSON. |
| An attempt already in GradeLLM | **Submissions** or **Grade work** and **Existing submission**. Choose a rubric, judges and tests for another run. |

For a connected course, enter the course and external assignment IDs requested
by that connector. Under **Incoming submissions**, map each external reference
to a local assignment. An explicit match takes priority over **Default assignment**.
If you only want selected references, leave the default empty and map them
individually. **Grade on import** queues a run for new work. Choose a default
rubric for the destination assignment first, or turn automatic grading off.

Use **Check source** to inspect what would be imported. For polling sources
with a preview, inspect ready, unchanged and unmapped counts, and correct
unmatched references in **Edit mapping**. Some providers only permit a
configuration check. **Sync now** queues the import. Wait for **Activity** to
confirm what arrived. The submission link filters by platform across all
connections for that platform. Identical polling results from the same
verified source are skipped. A new provider attempt, revision or submission
time counts as new work even when the files are identical. A failed grading
request can be retried from the original submission.

### Import from an S3 bucket

Use **Object storage (S3-compatible)** to collect work from a dedicated
inbox. GradeLLM keeps its own [application files and archives](minio.md) in
separate storage. The connector refuses the application bucket name and
the application’s configured access key ID. A connection with missing or
incomplete credentials cannot inherit the server’s AWS identity.

1. Create an account with `s3:ListBucket` for the intake prefix and
   `s3:GetObject` for the files inside it. The importer needs no write or
   delete access. Provide both `credentials.access_key_id` and
   `credentials.secret_access_key` through the connection’s secret fields.
2. Put each learner’s files in one folder. With prefix `week1/`,
   `week1/student-42/main.py` and `week1/student-42/README.md` form one
   submission for `student-42`. Files directly under the prefix share one
   submission called `_root`. Complete each folder before syncing. The
   connector skips previously imported folders on later polls.
3. Choose a default assignment in this workspace. For Amazon S3, omit
   `endpoint_url` and use the bucket’s actual region. The default region
   is `us-east-1`. For a compatible store, ask the operator to approve
   its S3 API hostname first. Use **Check source** before **Sync now**.

Each check or sync can scan up to 10 listing pages and 2,000 object
entries, including folder markers and previously imported work. Each
listing page is limited to 4 MiB. The total download limit is 64 MiB
across listings and files. The workspace’s per-file and per-submission
limits also apply. Use unique relative paths within each learner folder.
Nested folders and Unicode names are supported.

If a fetch exceeds a limit or contains an invalid path, GradeLLM leaves
the sync position unchanged. Correct the path or use a narrower prefix
that keeps each learner’s work together. For separate batches with the
same learner folder names, use separate connections so each has its own
import history.

For example, this `config` object selects a folder on a separate MinIO
service. Send it within `POST /api/v1/connections/` alongside
`"connector": "s3"`, a `label` and the `credentials` object. Replace
`integer-sums` with the local assignment slug.

```json
{
  "bucket": "practice-inbox",
  "prefix": "week1/",
  "region": "us-east-1",
  "endpoint_url": "https://inbox.example.edu:9000",
  "default_assignment": "integer-sums"
}
```

On the API and integration workers, add the exact hostname
`inbox.example.edu` to `GRADELLM_EGRESS_ALLOW_HOSTS` and restart the
affected services. This shared setting permits connections to the named
host even on a private network. Approve only a service you control.
Custom S3 origins require explicit host approval even when private
egress is enabled. Port 9000 is an exception for approved S3 sources
only. HTTPS is the default requirement. Use the API origin without a
path, query, user information or fragment. The importer uses path-style
requests and refuses redirects. If the service returns a redirect, check
the bucket region and API address before retrying.

### Submit from a server

Send a POST to `/api/v1/submissions/` with `Authorization: Bearer <key>`,
`X-Tenant: <workspace-slug>` and `Content-Type: application/json`. The service
key needs `submission.write`. Replace the example assignment slug first.

```json
{
  "assignment": "integer-sums",
  "learner_name": "Example learner",
  "external_learner_id": "student-42",
  "source": "course-portal",
  "external_ref": "attempt-001",
  "auto_evaluate": false,
  "files": [{"path": "solution.py", "content": "def add(a, b):\n    return a + b"}]
}
```

Use `content_base64` for binary files, or upload `files` as multipart form
data. Record the returned `submission.id`. To grade immediately, enable
`auto_evaluate`, grant `run.execute` and supply a rubric or use the
assignment default. Check the evaluation response as well as the submission
receipt. Never embed a service key in a site or learner-facing client.

## Route results

Create one connection per recipient or channel. In **Send results for** choose
**Selected assignments only** to restrict a connection to one class or task.
Ordinary notifications default to the whole workspace. Uncheck **Active** while configuring a
destination. Select only the events it needs.

| Event | Intended use |
| --- | --- |
| `submission.received` | Record receipt in a workflow. |
| `run.completed` | Signal completion before release. Use a staff-only destination. |
| `run.needs_review` | Notify a reviewer of work on hold. |
| `grade.released` | Publish a score to authorized recipients after release. |

After a submission commits, the integrations worker sends its receipt to
subscribed destinations. The worker retries failed destinations up to three
times and skips deliveries already recorded as successful for that attempt.
If a receiver accepts a request but the response is lost, the request can
arrive again. Webhook receivers can deduplicate receipts by `Idempotency-Key`
and CloudEvents receivers by event `id`.

Gradebooks that import submissions and repository commit updates require an
import signed for the corresponding connection. A manually supplied source label
cannot authorize a write-back. Earlier unsigned imports require a new
authenticated import. For write-only gradebooks, use the
[LTI roster mapping](integration-accounts.md#send-released-scores-to-lti-13)
or configure a single recipient as described below. Grouping or
disabling personal inbox notifications does not merge subscribed completion
events. Organization policy, including quiet hours for automatic release,
can suppress delivery. Check **Activity** for individual sends and failures.

For example, collect repository submissions with grading on import, send
review requests to a private ntfy topic and send only released scores to
a CloudEvents receiver. Limit both destinations to the same assignments.

![Push destinations in the integration catalog](../frontend/public/guides/push-destinations.jpg)

### Bind a gradebook to one recipient

Use one connection per learner and assignment for Open edX, Sakai, ILIAS,
Chamilo, OpenOLAT, Docebo, TalentLMS, Absorb LMS, Thinkific, Teachable,
LearnWorlds, Moodle web service grade push, Gradescope and the Google Classroom
add-on webhook. Each connection has a fixed destination. Check that the
remote account, enrollment, submission or callback belongs to the same learner
as the local mapping before activating it.

1. Find the learner UUID at `GET /api/v1/learners/` and the assignment UUID
   at `GET /api/v1/assignments/` in the destination workspace.
2. Select exactly one assignment and set `delivery_learner_id` to that local
   learner UUID. Keep the remote ID separate. For example, to update an existing
   Sakai connection, send this body to `PATCH /api/v1/connections/{id}/`.

```json
{
  "is_active": false,
  "config": {
    "delivery_assignments": ["02b86377-63aa-4959-b518-52651de641fd"],
    "delivery_learner_id": "45ca724b-b1d2-4108-a65e-bbc50fa446ec",
    "student_id": "sakai-account-734"
  },
  "subscribed_events": ["grade.released"]
}
```

3. Test the connection, verify the recipient in the LMS, then activate it.
   Release a practice grade for the mapped learner and check the remote score.
   A configuration test sends no grade and cannot confirm account ownership.

Existing connections without both mappings skip delivery until updated.
Only future releases for the selected learner and assignment can send a score.
Activating a connection does not replay earlier grades.

## Connect a notification service

Open **Integrations** and choose **Add connection** with the `integration.manage` permission.
Use **Find a connector** to filter installed platforms by name or an event
such as `run.needs_review`. Choose the platform, give the connection a label
and select the events to send. Clear **Active** to save a paused connection.
The organization’s connector and event settings also apply.

| Platform | Endpoint URL | Other fields |
| --- | --- | --- |
| ntfy | Server root, e.g. `https://notify.example.org/` | Topic and an access token with permission to publish to it |
| Gotify | Server root, e.g. `https://push.example.org` | Application token. GradeLLM appends `/message` to the URL |
| CloudEvents 1.0 | Full receiver URL, e.g. `https://events.example.org/grading` | Bearer token accepted by the receiver |

Use a private destination. Notifications can contain learner information
and scores. Enter the token in **Credentials** and leave it blank on edits
to retain the saved value. **Test connection** checks local configuration
for these three services. It does not send a notification or verify a
remote token. To confirm receipt, use a synthetic submission in a test
organization, check **Activity** and confirm delivery on the receiver.
Only HTTP 2xx responses count as success for these services.

CloudEvents uses structured JSON with the `application/cloudevents+json`
content type. The event type is prefixed with `org.gradellm.`, the source is
`/gradellm/tenants/{tenant_id}`, and `data` contains the event payload.

## Chat, workflows and telemetry

These outbound connectors accept subscriptions to `submission.received`,
`run.completed`, `run.needs_review` and `grade.released`. Use the event
selector to keep each destination limited to the information it needs.

| Connector | Configuration | Write-only credentials |
| --- | --- | --- |
| Lark, DingTalk, WeCom, Zoho Cliq | None | `webhook_url` for the bot or channel |
| Pushover | None | `app_token`, `user_key` |
| Pushbullet | None | `token` |
| Todoist | `project_id` | `token` |
| Grafana Loki, Splunk HEC, Windmill | `endpoint_url` | `token` |
| New Relic Logs | `endpoint_url` | `license_key` |
| Axiom | `dataset` | `token` |
| Activepieces, Node-RED, Pabbly Connect, Tines | None | `webhook_url` of a JSON HTTP trigger |

URL fields take full HTTPS receiver URLs including the ingestion path.
Windmill and the four JSON triggers receive an object with `source` set to
`gradellm`, the event name in `event` and the payload in `data`. Todoist
creates a task and marks reviews as priority 4. Test with a disposable
project or channel first. Check the received payload as well as the
delivery history. Some platforms report failures inside HTTP 200 responses.

The public directory at `/capabilities?section=integrations`
lists installed connectors and allows name searches. It exposes no saved
organization connections. Authorized users can open setup directly from a directory match. Local brand
images use [Simple Icons](https://simpleicons.org/) and
[SVG Logos](https://github.com/gilbarbara/logos). [Lucide](https://lucide.dev/)
supplies functional symbols where brand art is unavailable. Brand names
and trademarks belong to their respective owners.

## API discovery

- `GET /api/v1/connectors/` returns the installed catalog, supported events
  and the field names for `config` and write-only `credentials`.
- `GET /api/v1/connections/?search=review&page=1&page_size=20` searches the
  active organization's connection labels and connector names.
- `POST /api/v1/connections/` creates a connection. Send `connector`,
  `label`, `config`, `credentials`, `subscribed_events` and `is_active`.
  Use `config.endpoint_url` and `credentials.token` for the three services
  above. ntfy also needs `config.topic`.

## Security & SSRF

- Catalog deliveries use `egress.client()` to connect to the checked IP address. HTTPS verifies the original hostname. The client leaves redirects disabled.
- `egress.guard_config()` validates `url`, `base_url`, `lineitem_url`, `token_url`, `endpoint_url`, and `credentials.webhook_url`.

## Webhooks

- Configure `webhook_secret` in connection credentials.
- `GithubConnector` verifies `X-Hub-Signature-256` (`webhook_scheme = "github"`).
- `ConnectionViewSet.test()` runs a read-only probe without mutating `sync_state`.
