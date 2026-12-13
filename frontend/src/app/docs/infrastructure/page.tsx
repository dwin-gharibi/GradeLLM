import { GuidePage, guideMetadata } from "../guide-page";
import CodeSample from "../code-sample";
import Link from "../guide-link";

export const metadata = guideMetadata("infrastructure");

export default function Page() {
  return (
    <GuidePage slug="infrastructure">
      <h2 id="scope">Identify what this module creates</h2>
      <p>
        Use <code>infra/tofu</code> with Terraform or OpenTofu 1.6 or later.
        Choose one CLI per environment. The module provisions a VPC, PostgreSQL
        on RDS, a TLS Redis replication group, a versioned S3 submission bucket
        and a Kubernetes Secret. Supply the cluster, its namespace, workload
        identity, ingress, DNS, certificates and remote state bucket separately.
      </p>
      <aside>
        <strong>Check the network first.</strong> The security groups admit
        traffic from the new VPC’s private subnet ranges. A cluster in an
        existing VPC needs matching routing, DNS and approved security group
        rules. Verify the source addresses seen by RDS and Redis before
        installing GradeLLM.
      </aside>
      <h2 id="state">Prepare a private working directory</h2>
      <p>
        Use temporary AWS credentials and a Kubernetes provider identity scoped
        to the target namespace. Confirm the active AWS account and Kubernetes
        context independently. Set <code>KUBE_CONFIG_PATH</code> to the intended
        client configuration. Make sure the target namespace already exists.
      </p>
      <CodeSample label="Shell · Prepare the module">{`cd infra/tofu
umask 077
cp terraform.tfvars.example staging.tfvars
aws sts get-caller-identity
kubectl config current-context
kubectl get namespace gradellm
export KUBE_CONFIG_PATH="$HOME/.kube/config"`}</CodeSample>
      <p>
        Set the environment, region, availability zones and subnet ranges
        together. Confirm supported database versions in your region. Choose
        retention with the course administrator. Production enables multi-AZ
        PostgreSQL and deletion protection. Estimate database, networking, cache
        and storage costs before applying a plan.
      </p>
      <p>
        Use a restricted, versioned S3 backend with encryption and state locking
        configured for your chosen CLI. Store the backend settings outside the
        checkout. Give each environment a separate key. The plan and state may
        contain database passwords, Django secrets and learner infrastructure
        details. Never publish them as build logs.
      </p>
      <CodeSample label="HCL · Example backend settings">{`bucket  = "example-private-infrastructure-state"
key     = "gradellm/staging/terraform.tfstate"
region  = "eu-west-1"
encrypt = true`}</CodeSample>
      <h2 id="plan">Validate, estimate and approve</h2>
      <p>
        Save your backend settings at the path used below. Set{" "}
        <code>iac=terraform</code> for Terraform or <code>iac=tofu</code> for
        OpenTofu. Run each block in the same shell.
      </p>
      <CodeSample label="Shell · Plan without applying">{`iac=tofu
"$iac" fmt -check
"$iac" init -backend-config="$HOME/.config/gradellm/staging.hcl"
"$iac" validate
"$iac" plan -var-file=staging.tfvars -out=staging.tfplan
"$iac" show staging.tfplan`}</CodeSample>
      <p>
        Review replacements, retention windows, private subnet ingress and the
        destination of <code>gradellm-secrets</code>. Stop if an update would
        replace a database or bucket unexpectedly. Applying the reviewed plan
        creates billable resources.
      </p>
      <CodeSample label="Shell · Apply an approved plan">{`"$iac" apply staging.tfplan
"$iac" output -raw assets_bucket
kubectl -n gradellm get secret gradellm-secrets -o name`}</CodeSample>
      <h2 id="handoff">Connect the application</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">Resource</th>
            <th scope="col">What to verify</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>RDS</td>
            <td>
              From the application network, verify the database URL, TLS
              connection, migration permissions and connection budget.
            </td>
          </tr>
          <tr>
            <td>Redis</td>
            <td>
              Use separate broker, result and cache databases. Check TLS and
              your access controls. The module relies on private networking for
              Redis access. Where authentication is required, provision it and
              update all three URLs before rollout.
            </td>
          </tr>
          <tr>
            <td>S3</td>
            <td>
              Copy the bucket output and region into Helm storage values. The
              application identity needs access to objects. Test an upload and a
              separate worker read.
            </td>
          </tr>
          <tr>
            <td>Secret</td>
            <td>
              Match the namespace to Helm and set <code>existingSecret</code> to{" "}
              <code>gradellm-secrets</code>. Inject provider keys through the
              deployment’s secret manager.
            </td>
          </tr>
        </tbody>
      </table>
      <p>
        Install the <Link href="/docs/kubernetes#helm">Helm release</Link>. Keep
        the provider lock file for the environment. If the rollout stops, retain
        the infrastructure and investigate the failed check. Destroying the
        stack can discard submissions and grade history.
      </p>
    </GuidePage>
  );
}
