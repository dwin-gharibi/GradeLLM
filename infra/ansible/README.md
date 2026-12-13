# GradeLLM on one server

This playbook runs Compose behind Caddy on a dedicated Debian or Ubuntu host with systemd. It installs Docker Engine, Buildx and the Compose plugin. Only Caddy publishes ports. PostgreSQL and Redis use persistent Docker volumes. The API and Celery workers share `/opt/gradellm/media`. This deployment has one failure domain. For multiple hosts use [Helm](../helm/gradellm/README.md).

## Prepare the host

- Run Ansible Core 2.17+ from a checkout on the controller. No external collections are needed. Use a supported Debian or Ubuntu release with Python 3, SSH and sudo. Choose amd64 or arm64 and confirm that every image supports the target architecture.
- Point the public hostname at this server. Allow TCP 80 and 443 through your network firewall and keep your SSH listener reachable. Caddy obtains and renews the certificate.
- The role leaves UFW unchanged by default. To manage it, set `gradellm_manage_firewall: true` and `gradellm_ssh_port` to the server's SSH listener port. The role checks the active connection and permits SSH before enabling default-deny inbound rules. Use a fresh host and keep console access. [Docker-published ports can bypass UFW](https://docs.docker.com/engine/network/packet-filtering-firewalls/#docker-and-ufw).
- The target needs registry access as root. The default backend and frontend references use `ghcr.io/dwin-gharibi/gradellm/{backend,frontend}` tagged with the checkout's `VERSION`. Confirm the images exist or set `gradellm_backend_image` and `gradellm_frontend_image` to matching release references in your registry. Pin both by digest for production.

## Configure and deploy

Run these commands on the controller from the repository root. Edit `inventory.ini` to set the server, SSH user and optional `ansible_port`. Replace the example domain and email before running the playbook.

```sh
cd infra/ansible
cp inventory.example.ini inventory.ini
cat > production.yml <<'YAML'
gradellm_domain: grade.example.edu
gradellm_letsencrypt_email: ops@example.edu
gradellm_sandbox_provider: "none"
YAML
ansible-vault create vault.yml
```

In the Vault editor add two YAML keys with distinct, random, single-line string values. Generate them with a password manager. Use at least 50 characters for `gradellm_secret_key` and at least 24 for `gradellm_database_password`. Retain these values across upgrades. Changing a Vault value alone cannot rotate an initialized PostgreSQL password.

```sh
ansible-playbook -i inventory.ini site.yml --syntax-check
ansible-playbook -i inventory.ini site.yml --ask-vault-pass -e @vault.yml -e @production.yml
```

Add `--ask-become-pass` if sudo requires a password. The playbook checks for Compose 2.30+, validates Caddy, waits for PostgreSQL and Redis and checks for pending migrations. When migrations are needed, it stops the application, takes a backup and runs one temporary API container before starting the release. Plan a maintenance window. If that step fails, resolve the migration error before restarting any writers.

Verify the release from the server. The playbook also checks the API dependencies and HTTPS certificate.

```sh
sudo docker compose -f /opt/gradellm/compose.yml ps
sudo systemctl status gradellm-backup.timer
```

## Create the first workspace

Public registration and password reset are off by default. After migrations, run the following command in a private terminal on the server. Replace the example workspace name, slug and owner email.

```sh
sudo docker compose -f /opt/gradellm/compose.yml exec api \
  python manage.py create_workspace --name 'Lab' --slug lab --email owner@example.edu
```

Enter the password twice when prompted. Use at least 12 characters and keep it in a password manager. The command refuses an existing slug, email or username. It creates one workspace owner without Django staff privileges and records the creation in the audit log. Sign in at your HTTPS domain with the lowercase email and password.

The default judge is `heuristic`. To enable a model, add the corresponding `gradellm_anthropic_api_key` or `gradellm_openrouter_api_key` to Vault and set `gradellm_default_judges` to comma-separated installed judge IDs. Review [role defaults](roles/gradellm/defaults/main.yml) before changing concurrency or access.

## Execution and recovery

Executable grading is off until you set `gradellm_sandbox_provider: docker`. This grants the **runner and agent queue worker** root-equivalent Docker socket access. Use a dedicated trusted server, or keep it disabled and deploy [separate isolated workers](../helm/gradellm/README.md#sandbox-workers). The controller sends only [the sandbox Dockerfile](../docker/sandbox.Dockerfile) to the target for a [build with an empty context](https://docs.docker.com/build/concepts/context/#empty-context). No checkout, Vault or application settings enter the build.

The systemd timer runs at 03:00 server time. Each completed directory in `/opt/gradellm/backups` contains `database.dump` and `media.tar.gz`. Retention defaults to 30 days. Run `sudo systemctl start gradellm-backup.service` to take an extra backup and inspect `sudo journalctl -u gradellm-backup.service` for failures. Copy backups off-host with encryption. For a coordinated snapshot, pause writers before triggering the backup. Rehearse recovery into an empty PostgreSQL database with `pg_restore --no-owner --no-acl` and restore the matching media archive under `media/` with UID and GID 1001 before starting the application.
