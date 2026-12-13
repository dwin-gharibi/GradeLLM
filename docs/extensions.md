# Skill Lab and custom extensions

## Try an inspection

1. In **Skill Lab**, choose an inspection and run the sample. Paste UTF-8
   text to try your own file. The limit is 64 KiB per inspection. Inputs go
   to your GradeLLM API, so use synthetic samples when sharing a workspace.
2. Inspect the findings. The lab returns up to 24 findings with bounded text.
   It does not execute the submission, contact an AI model or write a grade.
3. Open **Grader agents**, create or edit a reviewer and select the skills
   it needs. Include read access. Save the profile and use it for a grading
   run. Check tool calls in the agent trace to see which skills the agent
   used. Assigning a skill makes it available to the reviewer. Use explicit
   tests for checks that must run on every submission.

| Inspection ID | Input |
| --- | --- |
| `table_quality` | CSV |
| `python_outline` | Python source |
| `html_accessibility` | HTML source |
| `json_shape` | JSON |
| `api_contract` | OpenAPI in JSON |
| `notebook_review` | Jupyter notebook JSON |
| `package_inventory` | package.json |
| `document_outline` | Markdown |

Static findings are evidence for a reviewer. For example, a check for
missing image descriptions cannot determine whether a description is
meaningful to a screen reader user.

## Organization permissions

The API resolves the active organization from the authenticated request.
`rubric.read` permits catalog access and previews. `rubric.write` permits
profile changes. `tenant.manage` permits managing custom extensions,
discovering remote tools and testing connections. Titles are unique per
organization. Renaming keeps the profile reference intact.

Open **Custom extensions** to create, edit, pause or remove a definition.
Detach it from profiles and plugins before deletion. Select its type when creating it.

- A **skill** looks for required terms, terms to avoid or both. It reports
  missing terms, first matching line numbers and occurrence counts.
- An **inspection plugin** runs one to four distinct checks on one file.
  Choose installed inspections and active custom skills in this workspace.
  A plugin cannot include another plugin, a command or an MCP tool.
- An **MCP** binding lets an assigned reviewer consult one read-only tool
  using administrator-defined arguments. Choose a trusted, scoped service
  account. GradeLLM sends the fixed arguments only. It does not forward
  model-selected parameters or submission contents to MCP.

## Build and test a report checklist

1. Open **Custom extensions** and select **New skill**. Give it the title
   **Report sections** and a description of when a grader should use it.
2. Under **Required terms**, enter `Method` and `Limitations` on separate
   lines. Enter `TODO` under **Terms to avoid**. A skill accepts up to 20
   distinct terms across both lists, with up to 96 characters per term.
3. Turn on **Whole words only**. Leave **Case sensitive** off. In
   **Sample text**, enter this short Markdown report.

   ```text
   # Method
   We compared three implementations.
   TODO describe limitations.
   ```

4. Select **Run sample**. Expect matches for Method on line 1 and
   Limitations on line 3, plus a warning for TODO on line 3. The word
   “limitations” in a sentence counts. Review the passage to decide if
   the learner actually described a limitation. Preview sends the draft
   checks and sample to the workspace API without saving anything.
5. Select **Create extension**. Choose **New plugin** and select **Report
   sections** along with the installed **Markdown outline** inspection
   (`document_outline`). Choose the report sample and run it again.
   Check the order of the results and use the up and down controls to
   adjust it. Give the plugin its own title and description and save it.
6. Grant the plugin and read access to a reviewer in **Grader agents**.
   This grants one combined tool. The plugin uses its own reviewer
   instructions and the current term rules from each referenced skill.
   You can grant a skill separately if a reviewer also needs to call it
   independently.

By default, matching ignores case and finds literal substrings, so
`Method` matches `methodology`. Whole-word matching requires that no
letter, number or underscore touches either end of the word or phrase.
Case-sensitive matching distinguishes `SQL` from `sql`. Regular
expressions are unsupported. The saved sample is visible to people with
Skill Lab access. Use synthetic text of up to 4,096 characters.

### Pause a shared skill

The skill lists its dependent plugins. Pausing it pauses those plugins
too, so a reviewer cannot accidentally run an incomplete set of checks.
Resume the skill first, then review and resume each plugin individually.
Alternatively, edit a paused plugin to remove the unavailable check.
Remove references even in paused plugins before deleting a skill.

## Personal libraries and shared changes

Use **Pin** to put an entry first and **Hide** to remove it from your view.
Open **Hidden in my library** to restore an entry. Skill Lab and Plugin
Library share these preferences in this browser for the current account
and organization. Hiding an entry leaves reviewer access and direct
links intact.

Administrators can use **Customize a copy** on an installed inspection
to create a workspace plugin with the original check selected. Add up
to three more checks. Use **Up**, **Down** and **Remove** to adjust the
ordered list. Give the new plugin its own name, instructions and sample.
Assign it explicitly to reviewers. The installed code stays unchanged.

Use **Edit** or **Delete** on a workspace entry in either library. You
can also **Duplicate** a local skill or plugin. No token or MCP binding
is copied. The extension manager supports searching names and descriptions,
filtering by type, and finding paused tools. Editing a definition affects
future uses by every reviewer with that grant. Preview the new findings in
Skill Lab. **Reset sample** restores the latest saved sample after editing
the input.

## API examples

Use the same authentication and organization headers as the grading API.
Post the following body to `/api/v1/skills/preview/` and check `findings`.

```json
{"skill":"table_quality","text":"name,score\nAlex,92\nJo,\n"}
```

Create a definition with `POST /api/v1/extensions/`.

```json
{
  "kind": "skill",
  "title": "Report sections",
  "description": "Find the method and limitations in a submitted report.",
  "terms": ["Method", "Limitations"],
  "avoid_terms": ["TODO"],
  "match_mode": "whole_word",
  "case_sensitive": false,
  "instructions": "Read each matching section before deciding whether it is complete.",
  "sample": "# Method\nWe compared three implementations."
}
```

Use the returned `name` as the preview's `skill` and in a grader profile's
`skills` list alongside `read`. Use the returned `id` for management.
Omit `match_mode` for the default `substring`. To create a plugin, replace
the example custom name below with the skill's returned `name` and post
to the same endpoint.

```json
{
  "kind": "plugin",
  "title": "Report review",
  "description": "Inspect Markdown structure and report terminology.",
  "checks": ["document_outline", "custom_0123456789abcdef0123456789abcdef"],
  "sample": "# Method\nWe compared three implementations."
}
```

| Operation | Endpoint |
| --- | --- |
| List definitions | `GET /api/v1/extensions/` |
| Test an unsaved skill or plugin | `POST /api/v1/extensions/preview/` with its kind, matching rules or checks, and sample |
| Read, update or remove one | `GET`, `PATCH` or `DELETE /api/v1/extensions/{id}/` |
| Pause | `PATCH /api/v1/extensions/{id}/` with `{"is_active":false}` |
| List remote tools | `POST /api/v1/extensions/discover/` with `endpoint` and optional `token` |
| Invoke a saved remote reference | `POST /api/v1/extensions/{id}/test/` |

## Deploy and operate

Apply the Django migrations before serving the new routes. Roll out the
same application version, installed inspectors and stable Django secret key
to the API and workers. Store the key in your deployment's secret manager.
Bearer tokens are encrypted using a key derived from that secret, the
organization and the extension ID. Re-enter tokens after rotating the
secret. On edit, omitting `token` retains it and an empty string clears it.
Changing the destination requires replacing or clearing a saved token.
Keep credentials out of descriptions, samples, arguments and URLs.

MCP uses Streamable HTTP over HTTPS with JSON or event-stream responses.
GradeLLM negotiates protocol versions 2025-11-25, 2025-06-18 and 2025-03-26.
It checks outbound network policy, caps each response at 256 KiB and
examines up to four pages and 100 eligible tools. Each call rechecks
`annotations.readOnlyHint`. This is a server declaration. Verify the
service and enforce read-only access on its side. Testing invokes the tool
with the saved arguments. Treat the response as untrusted evidence.

For new executable inspections, operators can install a reviewed Python
package in the API and worker images. Expose a module via the
`gradellm.plugins` entry point group. Its `setup()` function calls
`register_inspector(Inspector(name, title, description, filename, sample, analyze))`
from `gradellm.tools.inspections`. The analyzer accepts text and returns
a list of strings. Installed packages run with server privileges. Keep them
bounded, deterministic and free of network and filesystem side effects.
The web editor accepts declarative definitions only.
