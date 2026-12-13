import CodeSample from "./code-sample";
import Link from "./guide-link";

const release = `{
  "event": "grade.released",
  "sent_at": "2026-09-14T09:18:23.912300+00:00",
  "data": {
    "run_id": "2e43874a-588f-4708-99bc-09f50d86ebaa",
    "submission_id": "15ef14ef-d45a-4181-b4b4-36f692f65af0",
    "assignment_id": "d5068744-6f67-4312-a6f4-889ca30e2cbb",
    "assignment": "integer-sums",
    "points": 8.0,
    "max_points": 10.0,
    "letter": "B",
    "passed": true,
    "released_at": "2026-09-14T09:18:23.907112+00:00"
  }
}`;

const receiver = `import hashlib
import hmac
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from uuid import UUID

from flask import Flask, abort, request

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 65536
secret = os.environ["SIGNING_SECRET"].encode("utf-8")
assignment = UUID(os.environ["ASSIGNMENT_ID"])
database = os.environ["INBOX_PATH"]
if not secret:
    raise RuntimeError("Missing signing secret")

with closing(sqlite3.connect(database)) as db, db:
    db.execute("""
        CREATE TABLE IF NOT EXISTS releases (
            run_id TEXT NOT NULL,
            released_at TEXT NOT NULL,
            PRIMARY KEY (run_id, released_at)
        )
    """)

@app.post("/grade-events")
def receive():
    raw = request.get_data()
    digest = hmac.new(secret, raw, hashlib.sha256).hexdigest()
    expected = ("sha256=" + digest).encode("ascii")
    supplied = request.headers.get("X-GradeLLM-Signature", "").encode()
    if not hmac.compare_digest(expected, supplied):
        abort(401)

    try:
        message = json.loads(raw)
        if message["event"] != "grade.released":
            abort(400)
        sent = datetime.fromisoformat(message["sent_at"])
        age = datetime.now(timezone.utc) - sent
        if abs(age.total_seconds()) > 300:
            abort(400)
        data = message["data"]
        if UUID(str(data["assignment_id"])) != assignment:
            abort(403)
        run = str(UUID(str(data["run_id"])))
        released = datetime.fromisoformat(data["released_at"])
        if released.tzinfo is None:
            abort(400)
    except (KeyError, TypeError, ValueError, OverflowError):
        abort(400)

    with closing(sqlite3.connect(database)) as db, db:
        db.execute("""
            INSERT INTO releases VALUES (?, ?)
            ON CONFLICT (run_id, released_at) DO NOTHING
        """, (run, released.astimezone(timezone.utc).isoformat()))
    return "", 204`;

const checkReceiver = `from uuid import uuid4
from receiver import app, assignment, database, secret
import hashlib, hmac, json, sqlite3
from datetime import datetime, timezone

now = datetime.now(timezone.utc).isoformat()
run = str(uuid4())
body = json.dumps({
    "event": "grade.released",
    "sent_at": now,
    "data": {"run_id": run, "assignment_id": str(assignment), "released_at": now}
}).encode()
digest = hmac.new(secret, body, hashlib.sha256).hexdigest()
headers = {
    "Content-Type": "application/json",
    "X-GradeLLM-Event": "grade.released",
    "X-GradeLLM-Signature": "sha256=" + digest,
}
with app.test_client() as client:
    for raw in (body, body, body + b" "):
        response = client.post("/grade-events", data=raw, headers=headers)
        print(response.status_code)
with sqlite3.connect(database) as db:
    row = db.execute("SELECT count(*) FROM releases WHERE run_id = ?", (run,))
    print("Receipts:", row.fetchone()[0])`;

export default function DeliveryGuide() {
  return (
    <>
      <p>
        Connect a private course application to GradeLLM so it can record when
        an instructor releases a grade. Start with a practice assignment. The
        receiver below verifies each request and saves a receipt without storing
        scores or learner details.
      </p>

      <h2 id="events">Choose the event your application needs</h2>
      <p>
        A completed run can still be private. Subscribe a grade recipient to{" "}
        <code>grade.released</code> only. Keep review requests in staff systems.
        The <strong>Outgoing webhook</strong> connector supports four events.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Event</th>
            <th scope="col">When to use it</th>
            <th scope="col">
              Fields to read in <code>data</code>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">
              <code>submission.received</code>
            </th>
            <td>Record an incoming attempt.</td>
            <td>
              <code>submission_id</code> and <code>attempt</code>
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>run.completed</code>
            </th>
            <td>Update a staff processing tracker.</td>
            <td>
              <code>run_id</code> and <code>status</code>
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>run.needs_review</code>
            </th>
            <td>Ask an instructor to inspect a held grade.</td>
            <td>
              <code>run_id</code>, <code>reasons</code>, <code>confidence</code>{" "}
              and provisional points
            </td>
          </tr>
          <tr>
            <th scope="row">
              <code>grade.released</code>
            </th>
            <td>Record a published result.</td>
            <td>
              <code>run_id</code>, <code>released_at</code>, points and pass
              status
            </td>
          </tr>
        </tbody>
      </table>

      <h2 id="connection">Limit delivery to one assignment</h2>
      <ol>
        <li>
          Open <Link href="/integrations">Integrations</Link>, select{" "}
          <strong>Add connection</strong> and choose{" "}
          <strong>Outgoing webhook</strong>. Give the connection a unique label
          and turn off <strong>Active</strong>.
        </li>
        <li>
          Enter the final HTTPS URL of your receiver, including{" "}
          <code>/grade-events</code> for the example below. Use a host reachable
          from GradeLLM and permitted by your deployment’s outbound network
          policy.
        </li>
        <li>
          Generate a random secret for this connection. Save the same value in{" "}
          <strong>Credentials</strong> under <strong>signing secret</strong> and
          in your receiver’s secret store. Without this value, GradeLLM sends
          unsigned requests.
        </li>
        <li>
          Select <strong>Published grade and score</strong>. Under{" "}
          <strong>Send results for</strong>, choose{" "}
          <strong>Selected assignments only</strong> and select one practice
          assignment. Save the connection.
        </li>
      </ol>
      <p>
        For <Link href="/docs/api">API setup</Link>, use{" "}
        <code>integration.manage</code> to create, edit or test connections and{" "}
        <code>analytics.read</code> to list them and inspect activity. The
        connector ID is <code>webhook</code>. Set <code>config.url</code>,{" "}
        <code>credentials.signing_secret</code> and{" "}
        <code>subscribed_events</code>. Use local assignment UUIDs in{" "}
        <code>config.delivery_assignments</code>. An empty or omitted list on
        creation covers the entire workspace.
      </p>

      <h2 id="payload">Read a release request</h2>
      <p>
        GradeLLM sends an HTTP POST with{" "}
        <code>Content-Type: application/json</code>. The{" "}
        <code>X-GradeLLM-Event</code> header repeats the event name. Use the
        signed body to decide which action to take. Here is a formatted example
        of a release for the integer exercise.
      </p>
      <CodeSample label="JSON · grade.released">{release}</CodeSample>
      <p>
        <code>sent_at</code> is when GradeLLM prepared the request.{" "}
        <code>released_at</code> is when the grade became available. Use{" "}
        <code>submission_id</code> to look up the attempt in your own records.
        The release payload omits learner names, evidence and the instructor’s
        private release reason.
      </p>

      <h2 id="verification">Verify the signature before parsing JSON</h2>
      <p>
        Read the exact request bytes. Compute HMAC-SHA256 with the UTF-8 signing
        secret and prefix the lowercase hexadecimal digest with{" "}
        <code>sha256=</code>. Compare the result with{" "}
        <code>X-GradeLLM-Signature</code> in constant time. Changing whitespace
        or re-encoding the body changes the digest.
      </p>
      <p>
        Save this Flask example as <code>receiver.py</code> in a Python 3.11 or
        later environment. Set <code>SIGNING_SECRET</code>,{" "}
        <code>ASSIGNMENT_ID</code> and <code>INBOX_PATH</code> on the receiver.
        Use the UUID from your assignment and a writable path to a persistent
        SQLite file outside the web root. Serve the route over HTTPS.
      </p>
      <CodeSample label="Python · verify and record a release">
        {receiver}
      </CodeSample>
      <p>
        The five-minute clock tolerance and 64 KiB request limit are choices for
        this receiver. Keep both clocks synchronized. The database accepts each
        pair of <code>run_id</code> and <code>released_at</code> once. A second
        delivery of the same release returns 204 without a second receipt.
        Releasing the same run again with a new timestamp creates a new receipt.
      </p>
      <aside>
        <strong>Check publication before showing a score.</strong> A grade can
        go back on hold after delivery. For a learner-facing application, check
        the current <code>grade.released_at</code> on the{" "}
        <Link href="/docs/results">grading result</Link> and verify the
        learner’s access before displaying it. Keep GradeLLM service keys on
        your server.
      </aside>

      <h3>Check duplicate and altered requests</h3>
      <p>
        Run this separate script beside <code>receiver.py</code> with a test
        secret, a practice assignment UUID and a disposable database. Flask’s
        test client sends two identical requests, then appends a space to the
        body while keeping the signature. Expect 204, 204, 401 and one receipt.
      </p>
      <CodeSample label="Python · check the receiver">
        {checkReceiver}
      </CodeSample>

      <h2 id="delivery-check">Verify delivery and recover missed events</h2>
      <ol>
        <li>
          Choose <strong>Test connection</strong>. For an outgoing webhook this
          checks the saved configuration only. Choose <strong>Resume</strong>{" "}
          once the receiver is ready.
        </li>
        <li>
          <Link href="/docs/first-grade">Grade a practice submission</Link> and
          release it. Check for a 204 in the receiver’s access log and a receipt
          with the same run ID. Keep the secret and request body out of logs.
        </li>
        <li>
          Open the connection’s <strong>Activity</strong> or request{" "}
          <code>GET /api/v1/connections/{"{id}"}/activity/?limit=100</code>.
          Find <code>grade.released</code> in <code>syncs</code> with{" "}
          <code>direction</code> set to <code>outbound</code>. The{" "}
          <code>deliveries</code> array tracks inbound webhooks.
        </li>
      </ol>
      <table>
        <thead>
          <tr>
            <th scope="col">Symptom</th>
            <th scope="col">What to check</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">No outbound entry</th>
            <td>
              Confirm the release time, active connection, assignment scope and
              event subscription. Check workspace connector and event
              restrictions. Quiet hours can suppress notifications for automatic
              releases.
            </td>
          </tr>
          <tr>
            <th scope="row">Receiver returns 401</th>
            <td>
              Check that the signing secret matches on both sides and that your
              proxy preserves the signature header and raw body.
            </td>
          </tr>
          <tr>
            <th scope="row">Activity shows success but no receipt</th>
            <td>
              Check for a redirect to a login page or a different path. The
              connector leaves redirects disabled and treats responses below 400
              as successful. Use the exact receiver URL and return a 2xx
              response after saving the event.
            </td>
          </tr>
          <tr>
            <th scope="row">Timeout or failed request</th>
            <td>
              Check <code>succeeded</code> and <code>detail</code> on the sync
              entry. Look for an existing receipt before processing the release
              again.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        The generic outgoing webhook makes one POST per dispatch. It has no
        automatic retry loop or unique delivery ID. Reconcile missed results
        against <code>GET /api/v1/runs/{"{id}"}/</code> with{" "}
        <code>run.read</code>. Match the assignment and current release time
        before updating your records. Regrading creates a separate evaluation.
      </p>

      <h2 id="incoming">Receiving webhooks in GradeLLM</h2>
      <p>
        For a <Link href="/docs/integrations">submission source</Link> that
        supports incoming webhooks, copy its <strong>Inbound URL</strong> into
        the provider’s settings. Each connector has its own verification rules.
        GitHub uses <code>credentials.webhook_secret</code> and{" "}
        <code>X-Hub-Signature-256</code> for incoming requests.
      </p>
      <p>
        GradeLLM checks a recognized delivery ID such as{" "}
        <code>X-GitHub-Delivery</code>, falling back to a hash of the body. If
        the same connection already accepted the delivery or is processing it,
        the duplicate returns HTTP 200 with <code>duplicate: true</code> and{" "}
        <code>ingested: 0</code>. Check the original delivery in{" "}
        <strong>Activity</strong> to confirm the import. A 413 indicates a
        payload over the 5 MiB webhook limit. For a 429, respect{" "}
        <code>Retry-After</code>.
      </p>
    </>
  );
}
