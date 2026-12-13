import CodeSample from "../code-sample";
import Link from "../guide-link";
import { GuidePage, guideMetadata } from "../guide-page";

export const metadata = guideMetadata("minio");

export default function Page() {
  return (
    <GuidePage slug="minio">
      <h2 id="records">Find the original file</h2>
      <p>
        Suppose a learner uploads <code>lab/measurements.csv</code>. The API
        records the path, size and SHA-256 checksum in PostgreSQL. It stores the
        bytes under a key that includes the workspace slug, hash and filename.
        Grading a second time reuses the same submission. A new result gets its
        own run ID.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">How the file arrived</th>
            <th scope="col">Where to look</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Submission or connector upload</th>
            <td>
              Original bytes under <code>assets/&lt;workspace&gt;/</code>. Small
              text files can also have a database copy. Normal{" "}
              <Link href="/docs/multipart">submission requests</Link> store
              originals even when the client sends the text inline.
            </td>
          </tr>
          <tr>
            <th scope="row">CSV or JSON submission import in Exports</th>
            <td>
              <Link href="/docs/transfers#submission-files">Imported text</Link>{" "}
              stays in PostgreSQL. With MinIO enabled, confirming an import also
              saves each original under <code>assets/&lt;workspace&gt;/</code>.
              Previewing creates no objects. Older imports without a storage key
              still load from the database.
            </td>
          </tr>
          <tr>
            <th scope="row">Judge anything</th>
            <td>
              Inspection and ad hoc grading process files for that request
              without creating submission objects. The chosen judge can still
              receive the content. Check its data policy before sending it.
            </td>
          </tr>
          <tr>
            <th scope="row">Assignment archive</th>
            <td>
              A worker saves a ZIP under{" "}
              <code>exports/&lt;workspace&gt;/&lt;job-id&gt;/</code>. A
              synchronous report download returns the rendered bytes directly.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        Keep a matching backup of PostgreSQL and the file store. A bucket
        listing alone cannot tell you which attempt was released, which rubric
        graded it or who has access.
      </p>

      <h2 id="setup">Prepare a private MinIO bucket</h2>
      <p>
        Use the Docker overlay on a private development host. It runs one server
        on one host and uses HTTP inside Docker. For shared production
        infrastructure, go to{" "}
        <Link href="#production">Connect an external S3 service</Link>.
      </p>
      <p>
        Start at the repository root. Keep the same Compose project name as the{" "}
        <Link href="/docs/deployment#docker">base stack</Link> so it finds the
        right volumes. Set up your model provider and build the images first.
        The credential generator and MinIO build use the API image.
      </p>
      <CodeSample label="Shell · Build project images">
        {
          "docker compose -f docker-compose.yml build api frontend sandbox-image"
        }
      </CodeSample>
      <p>
        Run the generator once. It uses a network-disabled Docker container and
        writes separate owner and application credentials to{" "}
        <code>.env.minio</code>. If the file already exists, keep it and skip
        this command. Back it up privately.
      </p>
      <CodeSample label="Shell · First setup only">
        {"sh infra/docker/minio-env.sh"}
      </CodeSample>
      <p>
        In each new shell, load only the trusted file you generated. Keep the
        MinIO overlay last for every start and management command. Add any local
        overrides before it in the helper below. The default bucket is{" "}
        <code>gradellm</code>. To change it, set{" "}
        <code>GRADELLM_MINIO_BUCKET</code> consistently in every shell.
      </p>
      <CodeSample label="Shell · Define the storage stack">{`set -a
. ./.env.minio
set +a
gradellm_store() {
  docker compose -f docker-compose.yml -f docker-compose.minio.yml "$@"
}`}</CodeSample>
      <aside>
        <strong>Use a dedicated bucket.</strong> Provisioning disables anonymous
        access and configures the application account. The application can list
        the bucket and read and write under <code>assets/</code>,{" "}
        <code>exports/</code> and <code>health/</code>. Its delete permission
        covers only exports and health checks.
      </aside>
      <CodeSample label="Shell · Provision MinIO">{`gradellm_store build minio
gradellm_store up -d --no-build --wait minio
gradellm_store run --rm --no-deps minio-init`}</CodeSample>
      <p>
        Wait for the initialization job to confirm access. Open the MinIO
        console at <code>http://localhost:9101</code> with the owner values{" "}
        <code>GRADELLM_MINIO_ADMIN</code> and{" "}
        <code>GRADELLM_MINIO_PASSWORD</code>. The application uses{" "}
        <code>GRADELLM_MINIO_USER</code> and <code>GRADELLM_MINIO_SECRET</code>{" "}
        at <code>http://minio:9000</code> inside Docker. The S3 port stays
        private. Your GradeLLM login is unchanged.
      </p>

      <h2 id="pause">Prepare a new or existing installation</h2>
      <h3>Existing class with files on disk</h3>
      <ol>
        <li>
          Pause external writers and scheduled imports. Let active uploads
          finish. Stop the scheduler, frontend and API with{" "}
          <code>gradellm_store stop beat frontend api</code>.
        </li>
        <li>
          Wait for the queues to drain, then stop all four worker pools with{" "}
          <code>
            gradellm_store stop worker-evaluation worker-grader worker-runner
            worker-general
          </code>
          . Stop any additional workers as well.
        </li>
        <li>
          Back up PostgreSQL and <code>media-data</code> together. Include{" "}
          <code>gradellm-objects</code> if already in use. Retain space for both
          copies until you have verified a restore.
        </li>
      </ol>
      <h3>Database preparation</h3>
      <p>
        For either path, start PostgreSQL and Redis. For a fresh, empty
        installation, initialize the schema with the second command. For an
        existing class, use an image matching its current schema.
      </p>
      <CodeSample label="Shell · Database and queues">
        {"gradellm_store up -d --no-build --wait postgres redis"}
      </CodeSample>
      <CodeSample label="Shell · Empty database only">
        {
          "gradellm_store run --no-deps --rm api python manage.py migrate --noinput"
        }
      </CodeSample>

      <h2 id="migrate">Copy and verify existing files</h2>
      <p>
        Selecting S3 changes the storage backend for every workspace. It does
        not copy existing files. The migration command reads the old volume at{" "}
        <code>/app/mediafiles</code> and checks database references to uploaded
        files and ready ZIP archives. It skips database-only text and unrelated
        files. Keep writers paused and mount the source read-only where
        possible.
      </p>
      <CodeSample label="Shell · Inspect references without writing">{`check_media() {
  gradellm_store run --no-deps --rm api python manage.py migrate_object_storage "$@"
}
check_media`}</CodeSample>
      <p>
        Review <code>would_copy</code> and resolve any failures. To investigate
        one workspace, use <code>check_media --tenant practice-lab</code> with
        its actual slug. Run the final checks across all workspaces.
      </p>
      <CodeSample label="Shell · Copy missing objects and verify">
        {"check_media --apply && check_media --verify-only"}
      </CodeSample>
      <ul>
        <li>
          <code>copied</code> counts new objects. The command checks the source
          and reads back each upload. It refuses to overwrite a key.
        </li>
        <li>
          <code>verified</code> means the checksum matched the database,
          migration metadata or original file. <code>size_only</code> means an
          export had no source or recorded checksum. Open that ZIP and check the
          manifest and reports before relying on it.
        </li>
        <li>
          <code>failed</code> must be zero. If a file is missing or a checksum
          differs, keep both stores and resolve the reported record before
          switching. An empty database has no references to verify.
        </li>
      </ul>

      <h2 id="verify">Check the path from upload to download</h2>
      <CodeSample label="Shell · Start or resume after verification">{`gradellm_store up -d --no-build
gradellm_store ps --all
curl -fsS http://localhost:8000/api/v1/health/`}</CodeSample>
      <ol>
        <li>
          Check <code>checks.storage</code> for <code>ok</code>. The API writes
          one byte under <code>health/</code>, reads it and tries to delete it.
          The result can be cached for 60 seconds. Storage failure can return
          HTTP 200 with a degraded status. Liveness and readiness skip this
          probe.
        </li>
        <li>
          Sign in at <code>http://localhost:3000</code>. Open a previous
          submission and a valid archive if you migrated files. Submit a new{" "}
          <Link href="/docs/first-grade">practice solution</Link> with a
          recognizable filename. Check the receipt and the workspace prefix in
          the MinIO console.
        </li>
        <li>
          Run the practice test and inspect its{" "}
          <Link href="/docs/evidence">recorded output</Link>. Before starting a
          sandbox, the worker checks the workspace, submission, paths, sizes and
          hashes. It stages the extracted files from an uploaded ZIP. A private
          reviewer receives a fresh copy of the originals. OpenSandbox and
          Kubernetes receive working files through the runner, without access to
          the application’s S3 credentials.
        </li>
        <li>
          In <Link href="/exports">Imports and exports</Link>, find{" "}
          <strong>Assignment archives</strong>. Choose{" "}
          <strong>New export</strong>, select the practice assignment and{" "}
          <strong>Gradebook (CSV)</strong>, then choose{" "}
          <strong>Start export</strong>. Download the ready ZIP. Match the run
          ID in <code>manifest.json</code> and the points in the CSV to the
          result in GradeLLM.
        </li>
      </ol>
      <aside>
        <strong>Protect the download URL.</strong> Anyone holding the signed
        GradeLLM link can retrieve the archive while it is valid. Jobs expire
        after 72 hours by default. Requesting a fresh link does not extend the
        job. Keep URLs out of logs and chat. See{" "}
        <Link href="/docs/exports#api">export access and expiry</Link>.
      </aside>

      <h2 id="recover">Diagnose a failure and restore service</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">Symptom</th>
            <th scope="col">Next check</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Initialization fails</th>
            <td>
              Check <code>gradellm_store logs minio</code>, the bucket name and
              the original credentials. Avoid printing the rendered Compose
              configuration or secrets.
            </td>
          </tr>
          <tr>
            <th scope="row">Uploads work but a worker cannot open a file</th>
            <td>
              Confirm every worker uses the same endpoint, region, bucket and
              application account. Check the affected workspace with{" "}
              <code>--verify-only</code>. An API health check cannot verify
              worker access.
            </td>
          </tr>
          <tr>
            <th scope="row">A download fails</th>
            <td>
              Check job state and expiry. For a ready job, request a fresh link.
              For a missing object, verify the job’s key and restore the
              corresponding backup. Rebuild an expired archive if needed.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        After work finishes, <code>gradellm_store stop</code> keeps the volumes.
        Returning to base Compose is safe only while the media volume still
        matches the database. After new writes, pause all writers and restore a
        matching backup or reconcile every new key before switching back. The
        migration command only copies from disk to S3.
      </p>

      <h2 id="production">Connect an external S3 service</h2>
      <p>
        For production, use durable private storage with TLS, backups outside
        the application host and a tested restore procedure. Configure the API
        and worker pools consistently. Use workload identity where available or
        inject <code>AWS_ACCESS_KEY_ID</code> and{" "}
        <code>AWS_SECRET_ACCESS_KEY</code> through a secret manager.
      </p>
      <CodeSample label="Environment · Example S3-compatible endpoint">{`AWS_STORAGE_BUCKET_NAME=practice-course-private
AWS_S3_ENDPOINT_URL=https://objects.example.edu
AWS_S3_REGION_NAME=us-east-1
AWS_S3_ADDRESSING_STYLE=path`}</CodeSample>
      <p>
        Use the service’s S3 API origin and actual region. Choose path-style
        addressing only if required. GradeLLM uses Signature Version 4. Before
        migrating, verify support for SHA-256 upload checksums and conditional{" "}
        <code>PutObject</code> with <code>If-None-Match: *</code>. Repeat the
        upload and export exercise from each deployed pool. See{" "}
        <Link href="/docs/kubernetes">Kubernetes deployment</Link> and{" "}
        <Link href="/docs/infrastructure">AWS infrastructure</Link>.
      </p>
    </GuidePage>
  );
}
