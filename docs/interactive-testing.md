# Inspect scores and test submitted applications

Open **Runs**, choose a run, and start in **Breakdown**. The points column estimates
each source's contribution using its reading, active weight and available
points. Rounding, blocking checks, penalties, bonuses and manual overrides can
change the final score. Expand **Judge scores and reasoning** to see individual
model scores and explanations.

**Tests** shows instructor cases, weighted points, skipped or failed checks,
and recorded submission test counts. Expand a visible case to see its output
and duration. Quiet runners may provide counts without names. Runner output
is capped. A test suite's point total is separate from the rubric grade.
**Agents** shows captured tool calls, errors and screenshots. The latest
desktop frame can appear during a running investigation. Staff evidence
requires `run.read`. Learners retain the released report view.

The paginated endpoint `GET /api/v1/runs/{id}/evidence/` accepts
`group=tests`, `group=judgments` or `group=agents`, with an optional
`criterion` key. These groups exclude superseded observations. Python clients
can iterate `client.run_evidence(run_id, "tests")`.

## Set up an agent team

Open **Settings**, then **Grader agents** (`/settings/graders`). Reading and
previewing profiles requires `rubric.read`. Defining and editing profiles
requires `rubric.write`. Team settings and workspace extension management
require `tenant.manage`. For a walkthrough, see `/docs/agents` in the web app.

### Start with a file review

1. Select **Define a reviewer**. Name the reviewer **Input documentation**
   and use the identifier `input-documentation`. In **What it is for**, describe
   the input documentation criterion. In **Brief**, ask the reviewer to locate
   the README, quote the input format and explicitly report missing evidence.
2. Keep **Read the submission**. Under **Tool access**, choose **Selected tools
   only** and retain `ls` and `read_file`. Check **Effective tools** for exactly
   those names. New skills may bring prerequisites. Removing a prerequisite
   removes the skills that depend on it.
3. Choose **Read-only** under **Sandbox mode** and **Focused** under **Harness**.
   Select **Define**, then **Preview its prompt** in the saved profile’s menu.
   Check the tools and instructions before assigning the reviewer. Preview
   reads the saved profile without invoking a model, sandbox or remote tool.
4. Use **Edit…** and **Save changes** to revise the profile. A new active
   profile can be eligible for existing teams with unrestricted specialist
   selection. Reusing a built-in specialist’s identifier replaces that
   specialist while the custom profile is active.

For API provisioning, send this example to `POST /api/v1/graders/` once
in a practice workspace. The response includes the profile ID.

```json
{
  "slug": "input-documentation",
  "title": "Input documentation",
  "description": "Check that the README describes the required input format.",
  "brief": "Locate the README. Quote the input fields, their order and an example value. Identify missing details and any file you could not read.",
  "triggers": ["readme", "input format", "documentation"],
  "skills": ["read"],
  "tool_allowlist": ["ls", "read_file"],
  "sandbox_mode": "read_only",
  "harness": "focused",
  "max_steps": 12
}
```

Check `GET /api/v1/graders/{id}/preview/`. Expect `tools` to contain only
`ls` and `read_file`, and `model_call_limit` to be 3. Use
`PATCH /api/v1/graders/{id}/` to update the profile. When removing a skill,
remove any tool that depended on it in the same request.

### Select tools, workspace and harness

| Profile setting | Effect |
| --- | --- |
| `tool_allowlist: null` | Follow all tools from the selected skills, including future additions. This is the default. |
| `tool_allowlist: ["read_file"]` | Select a subset of tools the skills already grant. A tool outside that set fails validation. |
| `tool_allowlist: []` | Retain the selected skills but give the reviewer no direct tools. Use this for an explicit denial. An empty skill list alone can fall back to `read`. |
| `sandbox_mode: "shared"` | Use the investigation workspace. Reviewers can see each other’s scratch files. This is the default. |
| `sandbox_mode: "isolated"` | Allocate a fresh disposable copy per reviewer with the worker’s deployed provider. |
| `sandbox_mode: "read_only"` | Exclude `run_command`, `run_tests`, `write_probe_test`, `edit_file`, `write_file`, `test_browser` and `desktop`. Inspection and explicitly granted MCP tools remain eligible. |
| `harness: "standard"` | Permit a lead to consult eligible specialists under the team limits. This is the default. |
| `harness: "focused"` | Cap this reviewer at three model calls per investigation. A focused lead cannot delegate. Other grading stages can make additional calls. |

The saved allowlist and effective tools can differ. Read-only mode suppresses
blocked grants. Switching away from it can restore those grants. Remove
unwanted tools explicitly. A specialist uses its own grants even if its
lead has stricter limits. The worker controls the agent model and sandbox
provider. The profile’s **Model** field is informational.

For interactive work, **New browser reviewer** starts a profile with
`test_browser`. **New desktop reviewer** includes `desktop`. Both need a
graphical worker. Narrow the grants and test with synthetic files first.

### Grant a workspace extension or MCP reference

Use **Skill Lab** (`/skills`) to try an inspection on sample input. Choose
**Create reviewer** to open a profile with that skill. For a remote reference,
an administrator can open **Custom extensions** (`/extensions`), select
**Connect MCP** and provide an approved Streamable HTTP endpoint over HTTPS.
Use the separate token field when required. Keep secrets and learner data
out of the endpoint and fixed JSON arguments.

**Discover read-only tools** contacts the server. Choose the remote tool,
set its arguments and save the extension. **Test tool** makes a real call.
GradeLLM checks the server’s `readOnlyHint` before each invocation. Verify
the provider’s behavior independently. The reviewer cannot add arguments
or upload files through this tool. It receives up to 4,096 characters of
returned text.

In the reviewer editor, use **Find an MCP server** to select the extension.
For API clients, `GET /api/v1/skills/` lists the workspace’s `remote_` skill
and corresponding `mcp_` tool name. Include the skill alongside `read`,
then include the tool in any explicit allowlist. Check the saved preview.
Pausing an extension suppresses its tool while retaining existing grants.
Remove it from all reviewer profiles before deleting it.

### Apply the team to a practice assignment

Select **Configure team** and choose the assignment under **Apply settings to**.
Choose **Workspace defaults** only for changes intended across assignments.
Enable **Use grader agents**, select an active custom lead and review the
**Specialists** list. For a standard lead, an empty list permits every
other active specialist. Choose up to 12 distinct names to restrict that
list. Set **Maximum steps** and **Maximum self-reviews**, choose **Check**,
enter a reason and **Save**.

The configuration for the focused README exercise uses this section.
The empty specialist list is appropriate here because the lead is focused.
Review the list before changing that lead to standard.

```json
{
  "agents": {
    "enabled": true,
    "lead_profile": "input-documentation",
    "subagents": [],
    "max_steps": 12,
    "max_reflections": 0
  }
}
```

Start a new standard rubric run that includes `agent.langgraph`. A rubric
judge check can also request an investigation explicitly. Pipeline branches
use their own configured judges. Confirm what actually ran under **Agents**.
Compare the cited lines with the submitted README and try a second sample
without the file. Search **Evidence** for `agent.unavailable` (model),
`agent.no_sandbox` (no approved workspace), `agent.refused` (usage policy) or
`agent.sandbox_failed` (provider failure) if the investigation is missing.
A configured team needs a sandbox. Without one, the worker skips the team
review. A standalone judge may still return a reading-only verdict.

### Verify an image and a spoken answer

Use a synthetic chart and a short recording you can share with the provider.
The [voice and images walkthrough](http://localhost:3000/docs/agents#voice-and-images)
covers recording and playback. A graphical worker is optional for this check.

1. On the API and agent workers, set `GRADELLM_AGENT_MODEL` to an approved
   OpenRouter or LiteLLM route that supports tools and both inputs. Set
   `GRADELLM_AGENT_MEDIA_KINDS=image,audio`. The Compose LiteLLM overlay uses
   `GRADELLM_LITELLM_AGENT_MODEL` and `GRADELLM_LITELLM_AGENT_MEDIA_KINDS`.
   Recreate those services. Check that `GET /api/v1/judges/` lists both kinds
   for `langgraph-agentic`. This records the operator’s declaration. A live
   trial verifies the route.
2. In **Judge anything**, choose **Image pixels**, **Full recording** and
   `langgraph-agentic`. Ask which bar the speaker describes, whether the
   stated value agrees with the chart, and where each appears. Check the
   image location and timestamp. This exercises the final grader alone.
3. For a saved run, select the practice assignment in **Configuration**.
   Enable **Use grader agents** and **Send images and voice to the agent**
   (`agents.enabled` and `agents.native_media`). Check and save. Submit the
   same pair with a rubric criterion that covers both file kinds. The lead
   and final grader receive the matching originals, up to eight files and
   8 MiB combined per criterion. Supported formats are PNG, JPEG, WebP, GIF,
   WAV and MP3. Repeated tool turns or retries may incur extra charges.
4. Change only the spoken value and submit a new attempt. Check **Agents**
   and **Evidence** for the contradiction. If `agent.media_unavailable`
   appears, hold the result and check formats, limits, worker configuration
   and access to the originals. Another judge may have supplied a score.

## Add a graphical worker

Use a dedicated Linux VM or a self-hosted Linux machine with Docker. The
optional image adds Chromium, Playwright, a virtual X display and Python Tk.
Build from the checkout root. Use the LiteLLM overlay as well when running
agent investigations through the proxy.

```sh
docker build -t gradellm/sandbox:latest -f infra/docker/sandbox.Dockerfile .
docker build -t gradellm/desktop:latest -f infra/docker/browser.Dockerfile .
docker compose -f docker-compose.yml -f docker-compose.visual.yml up -d --build
```

For separate hosts, supply a shared database, private Redis broker and cache,
and the same object storage to the API and workers. With [S3 or MinIO](minio.md),
workers verify the original files before staging a sandbox copy. Keep storage
credentials on the services that access the bucket. A missing or damaged
object can prevent staging even when text is visible in the console. Enable
`GRADELLM_VISUAL_SANDBOX=1` in the API and graphical workers. Run Celery
asynchronously. Set `GRADELLM_SANDBOX_PROVIDER=docker` and
`GRADELLM_SANDBOX_IMAGE` on those workers. The worker and daemon must see
the same absolute `GRADELLM_SANDBOX_WORKDIR_ROOT`. Use a versioned image
in production so cache identity changes with the toolchain.

```sh
celery -A config worker -n desktop@%h -Q desktop --concurrency=1 --max-tasks-per-child=10
```

The separate desktop queue handles manual sessions. Automated agent
investigations run on the agent queue. Enable the image on both. For Kubernetes,
`infra/helm/gradellm/values-visual.yaml` provides an optional queue pool and
node placement example. Supply the registry and image tag for your build.
The chart keeps the host socket disabled by default. A Docker socket grants
host-level privileges. Keep the API, student code and other services away
from the socket. Use dedicated workers on isolated nodes or external worker
VMs. A cluster using containerd alone cannot run this Docker provider.
Protect worker access to storage, the broker and the cache. Use synthetic
data during tests. Review screenshot and transcript retention before using
personal data.

## Try a session

Staff with `run.read`, `run.execute` and `submission.read` can select
**Desktop** on a run. Choose an HTML page or a Python GUI entry file.
Use the onscreen controls to click, type sample data or send keys. The
browser serves submitted files from an isolated origin. It cannot reach
external sites. Files requiring other frameworks need a compatible image.
The display uses periodic screenshots. Each interaction
requests a fresh frame. Idle displays refresh about every five seconds.

One reviewer at a time can use a run's private copy. The session ends on
request, after a minute without a viewer, after four minutes of active use
or when the command budget runs out. It has no effect on grading. The web
API sends actions to a background worker. No public VNC or debugging port is
needed. The audit trail stores the action and principal. Text input is
excluded from audit payloads, though it may appear on the screen.
