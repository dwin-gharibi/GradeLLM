import { GuidePage, guideMetadata } from "../guide-page";
import CodeSample from "../code-sample";
import Link from "../guide-link";

export const metadata = guideMetadata("kubernetes");

export default function Page() {
  return (
    <GuidePage slug="kubernetes">
      <h2 id="choice">Choose a worker layout</h2>
      <p>
        Use Helm when test runners, model calls and exports need different
        resources or isolated nodes. The Kustomize base runs one shared worker
        deployment. Pick one owner for each installation so two controllers
        never update the same services.
      </p>
      <h2 id="prepare">Prepare the namespace</h2>
      <ol>
        <li>
          Confirm the cluster context, ingress controller, DNS, certificate and
          storage region. Verify that your network plugin enforces
          NetworkPolicy. The chart expects <code>ingress-nginx</code> and{" "}
          <code>monitoring</code> namespaces for those sources.
        </li>
        <li>
          Use an existing PostgreSQL database, Redis and object store or{" "}
          <Link href="/docs/infrastructure">provision them on AWS</Link>. Verify
          read and write access from a worker pod as well as the API.
        </li>
        <li>
          With the default worker placement, provision dedicated nodes labelled{" "}
          <code>gradellm.io/untrusted-workloads=true</code> for the runner and
          agent pools. Check taints, CPU, memory, autoscaler limits and image
          access.
        </li>
      </ol>
      <CodeSample label="Shell · Confirm cluster and namespace">{`kubectl config current-context
kubectl get nodes -L gradellm.io/untrusted-workloads
kubectl create namespace gradellm --dry-run=client -o yaml | kubectl apply -f -`}</CodeSample>
      <p>
        Supply the <code>gradellm-secrets</code> Secret before installation. Set
        a random <code>DJANGO_SECRET_KEY</code> of at least 50 characters,{" "}
        <code>DATABASE_URL</code>, <code>CELERY_BROKER_URL</code> and{" "}
        <code>REDIS_URL</code>. Use a separate{" "}
        <code>CELERY_RESULT_BACKEND</code> for results. Give the workload
        identity access to the submission bucket or use your secret store for
        storage credentials. Keep model and sandbox credentials out of values
        files.
      </p>
      <h2 id="values">Set the public URL and network boundaries</h2>
      <p>
        Start a private <code>release.yaml</code> with these values. Replace the
        domain, bucket and proxy range. Set <code>image.digest</code> and{" "}
        <code>frontend.image.tag</code> to published artifacts from the same
        release. Configure the registry and pull secret for private images.
      </p>
      <CodeSample label="YAML · Helm values">{`ingress:
  host: grade.example.edu
  tls:
    enabled: true
    secretName: gradellm-tls
storage:
  bucket: example-coursework
  region: eu-west-1
config:
  allowedHosts: grade.example.edu
  corsAllowedOrigins: https://grade.example.edu
  csrfTrustedOrigins: https://grade.example.edu
  trustedProxies: "192.0.2.8/32"
  defaultJudges: heuristic
  autoReleaseGrades: "false"
  extraEnv:
    GRADELLM_ALLOW_REGISTRATION: "false"
sandbox:
  provider: none`}</CodeSample>
      <p>
        Allow only your actual proxy hops in <code>trustedProxies</code>. Have
        the ingress overwrite forwarded protocol and sanitize forwarded client
        addresses. Otherwise login throttles may group an entire class under one
        address. Restrict access to health details and metrics at your edge.
      </p>
      <p>
        Set <code>networkPolicy.allowedEgressCIDRs</code> for approved storage
        and provider HTTPS endpoints. The default list is empty. Confirm
        database and Redis connectivity on their actual ports. The example
        permits static grading only. To run code, provision a{" "}
        <Link href="/docs/sandboxes">sandbox provider</Link>, worker credentials
        and dedicated control-plane egress. A direct Kubernetes sandbox needs a
        separate execution namespace and a <code>sandbox.workerImage</code>{" "}
        containing kubectl. Its init check verifies the client. Run a connection
        check to verify actual access.
      </p>
      <h3>Enable email recovery</h3>
      <p>
        By default the chart disables password reset until a mail backend is
        configured. For an authenticated STARTTLS relay, store{" "}
        <code>DJANGO_EMAIL_HOST_USER</code> and{" "}
        <code>DJANGO_EMAIL_HOST_PASSWORD</code> in a separate Secret. Add the
        following section with your verified sender and actual relay IPs. Only
        API pods receive these references.
      </p>
      <CodeSample label="YAML · Recovery mail">{`mail:
  host: relay.example.edu
  fromAddress: grades@example.edu
  port: 587
  existingSecret: gradellm-smtp
  egressCIDRs: ["192.0.2.25/32"]`}</CodeSample>
      <p>
        The chart derives the public console URL from the HTTPS ingress host.
        Override <code>config.extraEnv.GRADELLM_CONSOLE_URL</code> if it
        differs. Check the effective{" "}
        <Link href="/docs/deployment#access">sign-in policy</Link> and verify
        receipt with a practice account.
      </p>
      <h2 id="helm">Install or upgrade with Helm</h2>
      <p>
        Run these commands at the repository root. The migration hook runs
        before application rollout. Back up the database first. Review a
        rendered release before changing the cluster.
      </p>
      <CodeSample label="Shell · Render and check">{`chart=infra/helm/gradellm
helm lint "$chart" -f release.yaml
helm template gradellm "$chart" -n gradellm -f release.yaml > rendered.yaml
kubectl -n gradellm get secret gradellm-secrets gradellm-tls -o name`}</CodeSample>
      <CodeSample label="Shell · Roll out and verify">{`helm upgrade --install gradellm infra/helm/gradellm -n gradellm -f release.yaml --wait --timeout 20m
helm test gradellm -n gradellm --timeout 5m
kubectl -n gradellm get deployments,pods,jobs,hpa
kubectl -n gradellm exec -it deployment/gradellm-gradellm-api -- python manage.py create_workspace --name "Practice lab" --slug practice-lab --email owner@example.edu`}</CodeSample>
      <p>
        Run the last command once on a fresh install with a real owner email.
        The deployment name assumes the default chart name and release name
        above. Use the actual name if overridden. The password prompt requires a
        private terminal.
      </p>
      <h2 id="kustomize">Alternative release with Kustomize</h2>
      <p>
        In <code>infra/k8s</code>, update the production image references, host,
        origin, proxy and storage settings. Render once. These filters use yq
        v4. Provision secrets after creating the namespace. If a previous
        migration Job exists, inspect it and follow the completed-Job procedure
        in <code>infra/k8s/README.md</code> before continuing.
      </p>
      <CodeSample label="Shell · Render the production overlay">{`kustomize build infra/k8s/overlays/production > release-manifests.yaml
yq 'select(.kind == "Namespace" or .kind == "ConfigMap")' release-manifests.yaml | kubectl apply -f -`}</CodeSample>
      <CodeSample label="Shell · Migrate before starting workloads">{`set -eu
kubectl -n gradellm get secret gradellm-secrets -o name
yq 'select(.kind == "Job")' release-manifests.yaml | kubectl apply -f -
kubectl -n gradellm wait --for=condition=Complete job/gradellm-migrate --timeout=16m
yq 'select(.kind != "Job" and .kind != "Namespace" and .kind != "ConfigMap")' release-manifests.yaml | kubectl apply -f -
for service in api worker beat frontend
do
  kubectl -n gradellm rollout status deployment/gradellm-$service --timeout=65m
done`}</CodeSample>
      <h2 id="rollout">Decide whether to open traffic</h2>
      <p>
        Keep one Beat scheduler. Check queue age while grading a known answer.
        Enable HPA only with working metrics and use KEDA against the task
        broker for independent pool scaling. If a Job fails, stop the rollout,
        inspect its logs privately and compare the schema with the previous
        release. Rolling back images leaves migrations in place. Finish the{" "}
        <Link href="/docs/release">release checks</Link> before opening
        registration.
      </p>
    </GuidePage>
  );
}
