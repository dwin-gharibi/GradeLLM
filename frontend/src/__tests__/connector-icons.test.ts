import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { brandFor } from "@/components/brand-icon";
import { ConnectorSymbol } from "@/components/connector-symbol";
import marks from "@/lib/connector-marks.json";

const builtIns = `
  ably absorb activepieces airtable amplitude appwrite argocd asana aws_lambda_url
  axiom azure_blob azure_devops azure_function bale bamboo basecamp_campfire baserow
  betterstack bitbucket blackboard box brightspace buildkite canvas chamilo chanty
  circleci classroom_webhook clickup cloudevents cloudflare_worker coda codeberg
  confluence datadog dingtalk discord discord_bot discord_webhook docebo drone dropbox
  eitaa eventbridge figma flock forgejo gcp_cloud_function gcs_signed ghasedak gitea
  github gitlab gitter google_chat google_classroom google_drive google_sheets gotify
  gradescope grafana height honeycomb ifttt ilias jenkins jira juniora juniora_classroom
  kavenegar lark learnworlds linear loki lti_ags mailgun make mattermost mixpanel monday
  moodle moodle_webservice n8n netlify_hook new_relic_logs nextcloud nocodb node_red
  notion ntfy onedrive open_edx openolat opsgenie outline pabbly pagerduty pipedream
  posthog postmark power_automate pubsub pushbullet pusher pushover quera quera_judge
  redmine resend rocketchat ryver s3 s3_presigned sakai schoology segment sendgrid
  sentry shortcut slack slack_blocks slack_webhook slite smsir sns soroush sourcehut
  splunk_hec squadcast supabase talentlms teachable teamcity teams teams_adaptive
  teams_webhook tekton telegram telegram_bot thinkific tines todoist tray trello
  twilio twist vercel_hook victorops vonage webex webhook wecom windmill woodpecker
  workato wrike youtrack zapier zoho_cliq zulip
`
  .trim()
  .split(/\s+/);

describe("connector icons", () => {
  it("gives every built-in a brand or a connector-specific symbol", () => {
    const missing = builtIns.filter(
      (name) =>
        !Object.hasOwn(marks, name) &&
        !brandFor(name) &&
        !ConnectorSymbol({ name }),
    );
    expect(missing).toEqual([]);
  });

  it("uses the matching regional artwork across connector variants", () => {
    expect(marks).toMatchObject({
      bale: "bale",
      quera: "quera",
      quera_judge: "quera",
      juniora: "juniora",
      juniora_classroom: "juniora",
    });
  });

  it("resolves every local mark to a drawable SVG or a PNG with valid dimensions", () => {
    for (const key of Object.keys(marks)) {
      expect(key).toMatch(/^[a-z0-9_]+$/);
    }

    for (const mark of new Set(Object.values(marks))) {
      expect(mark).toMatch(/^[a-z0-9_-]+(?:\.png)?$/);
      const png = mark.endsWith(".png");
      const file = png ? mark : mark + ".svg";
      const data = readFileSync(
        join(process.cwd(), "public", "connectors", file),
      );
      if (png) {
        expect(data.subarray(0, 16).toString("hex"), file).toBe(
          "89504e470d0a1a0a0000000d49484452",
        );
        expect(data.readUInt32BE(16), file).toBeGreaterThan(0);
        expect(data.readUInt32BE(20), file).toBeGreaterThan(0);
        expect(data.subarray(-8, -4).toString("ascii"), file).toBe("IEND");
        continue;
      }

      const svg = new DOMParser().parseFromString(
        data.toString("utf8"),
        "image/svg+xml",
      ).documentElement;
      expect(svg.localName, file).toBe("svg");
      expect(svg.getAttribute("viewBox"), file).toBeTruthy();
      expect(
        svg.querySelector("path, circle, rect, polygon, ellipse"),
        file,
      ).not.toBeNull();
      expect(
        svg.querySelector("script, foreignObject, image"),
        file,
      ).toBeNull();
    }
  });
});
