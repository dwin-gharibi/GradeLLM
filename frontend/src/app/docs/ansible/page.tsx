import { GuidePage, guideMetadata } from "../guide-page";
import CodeSample from "../code-sample";
import Link from "../guide-link";

export const metadata = guideMetadata("ansible");

export default function Page() {
  return (
    <GuidePage slug="ansible">
      <h2 id="host">Prepare a dedicated Linux host</h2>
      <p>
        Use this path for a single server with a maintenance window. Caddy
        accepts HTTPS, the API and workers share a media directory, and
        PostgreSQL and Redis keep their data in Docker volumes. A host failure
        takes all of these services offline. For a multi-node installation, use{" "}
        <Link href="/docs/kubernetes">Kubernetes</Link>.
      </p>
      <ol>
        <li>
          Start with Debian or Ubuntu on amd64 or arm64, systemd, Python 3 and a
          user with SSH and sudo access. Point the public DNS name at the host.
          Allow inbound TCP 80 and 443 and preserve SSH.
        </li>
        <li>
          On the controller use Ansible Core 2.17 or later and the complete
          release checkout. The role installs Docker and checks for Compose 2.30
          or later. It leaves UFW unchanged by default.
        </li>
        <li>
          Confirm that the server can pull matching backend and frontend images.
          Set <code>gradellm_backend_image</code> and{" "}
          <code>gradellm_frontend_image</code> to full, pinned references in
          your registry. Defaults use the repository version.
        </li>
      </ol>
      <h2 id="vault">Keep deployment settings separate from secrets</h2>
      <CodeSample label="Shell · Prepare inventory">{`cd infra/ansible
cp inventory.example.ini inventory.ini
ansible-vault create vault.yml`}</CodeSample>
      <p>
        In the Vault editor, add <code>gradellm_secret_key</code> and{" "}
        <code>gradellm_database_password</code> as distinct random strings of at
        least 50 and 24 characters respectively. Keep them stable between
        releases. A change to Vault alone cannot rotate the password inside an
        existing PostgreSQL volume.
      </p>
      <p>
        Edit <code>inventory.ini</code> to identify the target, SSH user and
        port. Save these nonsecret options in <code>production.yml</code> and
        replace the example host and email.
      </p>
      <CodeSample label="YAML · Single server">{`gradellm_domain: grade.example.edu
gradellm_letsencrypt_email: ops@example.edu
gradellm_allow_registration: false
gradellm_auto_release: false
gradellm_sandbox_provider: "none"`}</CodeSample>
      <h2 id="deploy">Check the target and deploy</h2>
      <CodeSample label="Shell · Check before release">{`ansible -i inventory.ini gradellm --list-hosts
ansible-playbook -i inventory.ini site.yml --syntax-check`}</CodeSample>
      <p>
        Confirm that the inventory points at the intended server. Schedule a
        maintenance window. The role validates Compose and Caddy and checks
        migrations. With pending changes it stops writers, backs up the database
        and media, and runs migrations before starting the application.
      </p>
      <CodeSample label="Shell · Apply on the selected host">{`ansible-playbook -i inventory.ini site.yml --ask-vault-pass -e @vault.yml -e @production.yml`}</CodeSample>
      <p>
        If sudo needs a password, add <code>--ask-become-pass</code>. When a
        migration fails, keep writers stopped until you have verified the
        database and resolved the error. Keep logs containing credentials or
        recovery links private.
      </p>
      <h2 id="owner">Check TLS and create the first owner</h2>
      <p>
        On the server, verify each container and check that the sign-in options
        endpoint answers through Caddy. For a new workspace, replace the example
        name, slug and email and enter a unique password twice when prompted.
      </p>
      <CodeSample label="Shell · First workspace">{`cd /opt/gradellm
sudo docker compose -f compose.yml ps
curl -fsS https://grade.example.edu/api/auth/options/
sudo docker compose -f compose.yml exec api python manage.py create_workspace --name "Practice lab" --slug practice-lab --email owner@example.edu`}</CodeSample>
      <p>
        The owner manages the workspace. Platform administration stays separate.
        The role starts with public registration and password recovery disabled.
        Verify the <Link href="/docs/deployment#access">effective options</Link>{" "}
        before inviting a second person. The default judge runs offline.
      </p>
      <h2 id="runner">Decide whether to run submitted code</h2>
      <p>
        To opt in on a dedicated, trusted host, set{" "}
        <code>gradellm_sandbox_provider</code> to <code>docker</code> and run
        the playbook again. The role builds the sandbox image on the server and
        grants the runner Docker socket access. That access gives the runner
        control over the host. For a shared production service, separate
        untrusted execution from the database and application hosts. Verify the{" "}
        <Link href="/docs/sandboxes">execution boundary</Link> with a practice
        test before accepting code.
      </p>
      <h2 id="restore">Prove that a backup can be restored</h2>
      <CodeSample label="Shell · Backup status">{`sudo systemctl status gradellm-backup.timer
sudo journalctl -u gradellm-backup.service --since yesterday
sudo ls -lt /opt/gradellm/backups`}</CodeSample>
      <p>
        Store encrypted off-host copies of both <code>database.dump</code> and{" "}
        <code>media.tar.gz</code> from the same backup. Restore to an isolated
        host with outbound deliveries disabled. Open a known report and download
        its original files. Record the restore time and follow the{" "}
        <Link href="/docs/release">release checklist</Link>.
      </p>
    </GuidePage>
  );
}
