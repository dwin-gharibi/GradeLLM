import type { Scene } from "@/components/grading-scene";
import { SITE_ONLY } from "@/lib/site-mode";

export const categories = [
  {
    id: "Start here",
    label: "Start here",
    scene: "question",
    description:
      "Learn the basics or follow the steps for handing in your own work.",
  },
  {
    id: "Assessment design",
    label: "Assessment design",
    scene: "rubric",
    description:
      "Choose what earns points, then test the grading rules before using them in class.",
  },
  {
    id: "Submissions",
    label: "Submissions",
    scene: "files",
    description:
      "Collect code and documents, check revisions and connect your course.",
  },
  {
    id: "Review",
    label: "Review",
    scene: "review",
    description:
      "Follow a score back to the evidence and decide what to publish.",
  },
  {
    id: "Workspace",
    label: "Workspace",
    scene: "team",
    description:
      "Manage people, model access and defaults for your organization.",
  },
  {
    id: "Developers",
    label: "Developers",
    scene: "input",
    description:
      "Save submissions and receive signed results in your own application.",
  },
  {
    id: "Operations",
    label: "Operations",
    scene: "build",
    description:
      "Deploy the service, check system health and look up unfamiliar status labels.",
  },
] as const;
export type Guide = {
  slug: string;
  nav: string;
  title: string;
  summary: string;
  group: (typeof categories)[number]["id"];
  scene: Scene;
  keywords: string;
};
export const guides = [
  {
    slug: "",
    nav: "Introduction",
    title: "GradeLLM guide",
    group: "Start here",
    scene: "pipeline",
    summary:
      "Follow a submission from the first answer to a published grade. Learn how the rubric, tests and judges work together, and when to step in.",
    keywords: "overview workflow quick start teacher student",
  },
  {
    slug: "first-grade",
    nav: "Your first grade",
    title: "Grade your first solution",
    group: "Start here",
    scene: "question",
    summary:
      "Build a short Python exercise and check two answers. A single negative-number test shows why their scores differ.",
    keywords:
      "create question add assignment upload answer learner solution python run tutorial",
  },
  {
    slug: "learners",
    nav: "Student guide",
    title: "Hand in work and find your feedback",
    scene: "profile",
    summary:
      "Find the right assignment, submit two files, check your receipt and understand when you can try again.",
    keywords:
      "learner student hand in homework upload attempt result feedback my grades",
    group: "Start here",
  },
  {
    slug: "class-setup",
    nav: "Class setup",
    title: "Prepare a class for its first assignment",
    group: "Start here",
    scene: "schedule",
    summary:
      "Set up a course workspace, enrol a practice student and check what they can see before the first deadline.",
    keywords: "class enrollment teaching student assignment setup onboarding",
  },
  {
    slug: "grading",
    nav: "Rubrics, judges and tests",
    title: "Decide what earns credit",
    group: "Assessment design",
    scene: "rubric",
    summary:
      "Set criteria and weights, choose a judge panel and tie executable tests to the right part of the rubric.",
    keywords:
      "criteria scoring modes consensus sandbox confidence disagreement instructor weight threshold",
  },
  {
    slug: "tests",
    nav: "Writing tests",
    title: "Design tests that catch mistakes",
    scene: "checklist",
    summary:
      "Define a test suite for an integer function. Check the expected answers and point values against a solution you know is wrong.",
    keywords:
      "test cases assert sandbox fixtures suite hidden unit stdin output timeout points",
    group: "Assessment design",
  },
  {
    slug: "judges",
    nav: "Judge panels",
    title: "Calibrate a panel of judges",
    scene: "judge",
    summary:
      "Score a short explanation on a five-point scale. Compare individual decisions and see how the consensus method changes the result.",
    keywords:
      "judges prompt panel models agreement confidence median mean lowest highest disagreement reasoning",
    group: "Assessment design",
  },
  {
    slug: "pipelines",
    nav: "Grading pipelines",
    title: "Build a grading pipeline",
    scene: "pipeline",
    summary:
      "Choose which checks contribute to a grade, decide how to combine their scores and compare two pipeline versions.",
    keywords:
      "stage grader evaluation pipeline steps policy weights flow failure version",
    group: "Assessment design",
  },
  {
    slug: "agents",
    nav: "Grader agents",
    title: "Give reviewers a focused brief",
    group: "Assessment design",
    scene: "team",
    summary:
      "Build a reviewer for one criterion, set its tool permissions and inspect the evidence it returns.",
    keywords:
      "reviewer MCP harness web search agent skills specialist delegate tools OpenRouter live example",
  },
  {
    slug: "extensions",
    nav: "Skills and plugins",
    title: "Build and test a custom inspection",
    group: "Assessment design",
    scene: "build",
    summary:
      "Turn a recurring check into a skill, combine it with a plugin and give the right reviewer permission to use it.",
    keywords: "custom extensions inspector tools plugin library skill lab",
  },
  {
    slug: "inputs",
    nav: "Judge anything",
    title: "What can I submit?",
    group: "Submissions",
    scene: "files",
    summary:
      "Inspect what GradeLLM can read from code, documents and images before you ask a judge to evaluate the work.",
    keywords:
      "pdf word doc docx image audio video OCR attachment upload notebook text file visual media code editor",
  },
  {
    slug: "file-checks",
    nav: "File inspection",
    title: "Check what arrived in a submission",
    group: "Submissions",
    scene: "inspect",
    summary:
      "Check a file’s detected type, extracted text and worker observations. Investigate scanned pages and notebook outputs before you assign points.",
    keywords: "extraction OCR scan image PDF notebooks media files text",
  },
  {
    slug: "course",
    nav: "Grading a class",
    title: "Grade a class and check revisions",
    group: "Submissions",
    scene: "people",
    summary:
      "Compare three solutions to one question. Find a gap in the test suite, revise it and decide what feedback to release.",
    keywords:
      "students batch class tutorial tests regrade revisions compare attempts feedback",
  },
  {
    slug: "integrations",
    nav: "Integrations",
    title: "Collect work and deliver grades",
    group: "Submissions",
    scene: "connect",
    summary:
      "Bring a course into GradeLLM, map its assignments and send published results to the right gradebook or channel.",
    keywords:
      "notifications push events webhooks sources Canvas Moodle GitHub ntfy Telegram automation sync delivery import",
  },
  {
    slug: "connectors",
    nav: "Connector setup",
    title: "Set up a connector",
    group: "Submissions",
    scene: "catalog",
    summary: SITE_ONLY
      ? "Prepare an account, map a practice assignment and verify a transfer before connecting your class."
      : "Choose a platform to see the account, permissions and fields you need. Verify one transfer before connecting your class.",
    keywords:
      "connector catalog GitLab LTI Quera Juniora Bale Telegram Slack Discord gradebook sync",
  },
  {
    slug: "results",
    nav: "Review and release",
    title: "Explain and publish a grade",
    group: "Review",
    scene: "score",
    summary:
      "Trace a deduction to its evidence. Compare attempts, resolve a disputed score and check what the learner can see.",
    keywords:
      "grading results review queue override feedback late adjustment correction marks compare score",
  },
  {
    slug: "evidence",
    nav: "Evidence explorer",
    title: "Trace a deduction to its source",
    group: "Review",
    scene: "history",
    summary:
      "Find the test, measurement or judgment behind a score. Check what ran, what was skipped and whether the evidence supports a deduction.",
    keywords: "source observations deterministic evidence explorer confidence",
  },
  {
    slug: "compare",
    nav: "Compare runs",
    title: "Explain a change in score",
    scene: "compare",
    summary:
      "Check the two submissions and grading settings side by side. Find the criterion that moved and inspect the evidence behind it.",
    keywords:
      "comparison changes diff pinned settings revisions attempt versions observations",
    group: "Review",
  },
  {
    slug: "integrity",
    nav: "Integrity and flags",
    title: "Investigate a flagged submission",
    scene: "integrity",
    summary:
      "Examine shared code, distinguish templates from unusual overlap and document a decision before you release a grade.",
    keywords:
      "red flags integrity copied similarity matches plagiarism disputes holds dismiss",
    group: "Review",
  },
  {
    slug: "exports",
    nav: "Exports",
    title: "Download a gradebook and evidence",
    scene: "archive",
    summary:
      "Prepare a class spreadsheet, check which attempts it contains and verify redaction before sharing a private archive.",
    keywords:
      "export archive report download CSV Excel XLSX ZIP PDF evidence signed link privacy redaction",
    group: "Review",
  },
  {
    slug: "transfers",
    nav: "Imports and exports",
    title: "Move class records between systems",
    group: "Review",
    scene: "files",
    summary:
      "Preview a file before importing it, correct unreleased scores and prepare reports for staff or learners.",
    keywords:
      "csv pdf import export reports spreadsheets grades corrections sharing scoreboards",
  },
  {
    slug: "workspace",
    nav: "Workspace settings",
    title: "Manage a workspace",
    group: "Workspace",
    scene: "settings",
    summary:
      "Give people the access they need, configure an assignment exception and adjust the console for your team.",
    keywords:
      "personalization teams key permission role members user account service profile settings theme appearance organization",
  },
  {
    slug: "policies",
    nav: "Grading policies",
    title: "Change a policy for one assignment",
    group: "Workspace",
    scene: "rules",
    summary:
      "Trace inherited settings, check a proposed override and undo a change without disturbing the rest of a class.",
    keywords:
      "configuration inherited history rollback defaults settings rules release",
  },
  {
    slug: "access",
    nav: "Members and API keys",
    title: "Grant the right level of access",
    scene: "access",
    summary:
      "Choose a role, add an existing account and issue a service key. Rotate or revoke access when a person or an application leaves.",
    keywords:
      "membership role admin teacher student invite revoke token scope permissions rotate service secret",
    group: "Workspace",
  },
  {
    slug: "gateway",
    nav: "Model gateway",
    title: "Manage model access and cost",
    scene: "metrics",
    summary:
      "Check which models are available, limit what a service key can spend and trace a refused request in the ledger.",
    keywords:
      "models provider usage budget gateway rate limit spend cost refusal ledger",
    group: "Workspace",
  },
  {
    slug: "sandboxes",
    nav: "Sandboxes and web access",
    title: "Control where agents work",
    group: "Workspace",
    scene: "access",
    summary:
      "Assign a private runner, limit commands and decide which reviewers can consult public sources.",
    keywords:
      "security isolation docker opensandbox kubernetes VM cubesandbox Tavily Firecrawl Exa web search fetch sandbox",
  },
  {
    slug: "api",
    nav: "API reference",
    title: "Use the GradeLLM API",
    group: "Developers",
    scene: "input",
    summary:
      "Authenticate a server, submit files, request a grading run and retrieve the result. Try the examples in a practice workspace.",
    keywords:
      "curl REST endpoints API JSON bearer token authorization scopes auth X-Tenant python schema requests polling status errors 401 403 429",
  },
  {
    slug: "multipart",
    nav: "Multipart uploads",
    title: "Submit several files at once",
    group: "Developers",
    scene: "archive",
    summary:
      "Send a solution and its supporting files in one request. Verify every path, retry a timeout safely and start grading from the receipt.",
    keywords:
      "files multipart/form-data upload formdata curl python requests idempotency retries metadata inline_files zip 413 attachments",
  },
  {
    slug: "webhooks",
    nav: "Signed webhooks",
    title: "Receive published grades",
    group: "Developers",
    scene: "trace",
    summary:
      "Connect a course application to GradeLLM. Verify a signed release, handle duplicate requests and recover a missed event.",
    keywords:
      "webhooks hmac event delivery signature notifications grade.released github secret webhook python flask",
  },
  {
    slug: "api-workflow",
    nav: "Python SDK",
    title: "Grade a submission with Python",
    group: "Developers",
    scene: "brief",
    summary:
      "Follow one submission from a Python client through grading to a saved report. Handle timeouts and inspect the result before retrying.",
    keywords: "python SDK client polling automation retry report",
  },
  {
    slug: "system-design",
    nav: "System design",
    title: "How a grading run works",
    group: "Operations",
    scene: "build",
    summary:
      "Follow a submission through storage, queues, sandbox checks and model routing. Learn where to look when an evaluation stalls.",
    keywords:
      "architecture diagram system design redis storage cache postgres docker celery worker queue Kubernetes scaling security isolation LiteLLM model routing proxy KEDA S3 gateway",
  },
  {
    slug: "deployment",
    nav: "Deployment",
    title: "Run GradeLLM",
    group: "Operations",
    scene: "build",
    summary:
      "Start GradeLLM with Docker Compose, choose a hosting plan and configure registration, sign-in and recovery for your installation.",
    keywords:
      "registration sign-in password login reset platform admin signup disable K8s Docker Compose Kubernetes Helm Kustomize caches Redis PostgreSQL Celery scaling install system design self hosting",
  },
  {
    slug: "minio",
    nav: "MinIO and object storage",
    title: "Store and verify submission files",
    group: "Operations",
    scene: "storage",
    summary:
      "Connect a private MinIO bucket, move existing uploads and check that a worker can grade the original files and produce a downloadable archive.",
    keywords:
      "S3 AWS object storage MinIO bucket migration migrate_object_storage storage key checksum SHA-256 Docker media mediafiles assets backups restore export archive signed link",
  },
  {
    slug: "kubernetes",
    nav: "Kubernetes",
    title: "Deploy workers on Kubernetes",
    group: "Operations",
    scene: "queue",
    summary:
      "Choose Helm or Kustomize, apply one migration, check every queue and release a practice grade before routing live work.",
    keywords:
      "K8s kubectl ingress Helm Kustomize KEDA HPA cluster scaling deployment SMTP pods mail rollback",
  },
  {
    slug: "ansible",
    nav: "Ansible",
    title: "Run GradeLLM on one server",
    group: "Operations",
    scene: "settings",
    summary:
      "Install Docker Compose behind Caddy with Ansible. Configure the first owner, check TLS and rehearse a restore.",
    keywords:
      "Debian Ubuntu SSH bootstrap Docker Compose Caddy Ansible Vault backups TLS UFW VPS",
  },
  {
    slug: "infrastructure",
    nav: "Terraform & OpenTofu",
    title: "Provision storage and queues on AWS",
    group: "Operations",
    scene: "archive",
    summary:
      "Plan a VPC, PostgreSQL, Redis and S3 for an existing cluster. Connect the outputs to the Helm release.",
    keywords:
      "AWS subnet Terraform OpenTofu S3 RDS ElastiCache state infrastructure HCL Kubernetes Redis VPC",
  },
  {
    slug: "release",
    nav: "Release checklist",
    title: "Verify a release before opening access",
    group: "Operations",
    scene: "checklist",
    summary:
      "Use two practice accounts to check uploads, grading, review, release and delivery. Decide when to pause a rollout.",
    keywords:
      "security testing permissions credentials scale go live migration rollout smoke tests monitor recovery",
  },
  {
    slug: "troubleshooting",
    nav: "Troubleshooting",
    title: "Find where grading stopped",
    group: "Operations",
    scene: "inspect",
    summary:
      "Start with the symptom. Check access, queues, missing scores and delivery, then collect the details a support engineer needs.",
    keywords:
      "diagnose support sign in password reset login stuck pending failed scores release imports notifications Docker health check queues worker email gradebook",
  },
  {
    slug: "glossary",
    nav: "Glossary",
    title: "Grading terms and status labels",
    scene: "inspect",
    summary:
      "Look up the difference between an attempt and a run, how to read confidence and when a learner can see a result.",
    keywords:
      "definitions terms meanings status pending failed completed needs_review grade visibility troubleshooting",
    group: "Operations",
  },
] as const satisfies readonly Guide[];
export const guideUrl = (guide: Guide) =>
  guide.slug ? "/docs/" + guide.slug : "/docs";
