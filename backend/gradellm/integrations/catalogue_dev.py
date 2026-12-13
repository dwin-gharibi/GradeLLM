from __future__ import annotations

import base64
import json

from gradellm.integrations.catalogue import ApiSink, WebhookSink, headline, install

COMPLETED = ("run.completed", "grade.released")


def _state(payload: dict) -> str:
    points = float(payload.get("points") or 0)
    maximum = float(payload.get("max_points") or 0)
    threshold = float(payload.get("pass_mark") or 0.6)
    return "success" if maximum and points / maximum >= threshold else "failure"


DEV_SPECS = [
    ApiSink(
        "gitea",
        "Gitea",
        endpoint=lambda c: (
            f"{c.config['base_url'].rstrip('/')}/api/v1/repos/{c.config['owner']}"
            f"/{c.config['repo']}/statuses/{c.config['sha']}"
        ),
        body=lambda event, payload, c: {
            "state": _state(payload),
            "context": "gradellm",
            "description": headline(event, payload)[:140],
        },
        auth=lambda c: {"Authorization": f"token {c.credentials['access_token']}"},
        required_config=("base_url", "owner", "repo", "sha"),
        secret_config=("access_token",),
        events=COMPLETED,
    ),
    ApiSink(
        "forgejo",
        "Forgejo",
        endpoint=lambda c: (
            f"{c.config['base_url'].rstrip('/')}/api/v1/repos/{c.config['owner']}"
            f"/{c.config['repo']}/statuses/{c.config['sha']}"
        ),
        body=lambda event, payload, c: {
            "state": _state(payload),
            "context": "gradellm",
            "description": headline(event, payload)[:140],
        },
        auth=lambda c: {"Authorization": f"token {c.credentials['access_token']}"},
        required_config=("base_url", "owner", "repo", "sha"),
        secret_config=("access_token",),
        events=COMPLETED,
    ),
    ApiSink(
        "codeberg",
        "Codeberg",
        endpoint=lambda c: (
            f"https://codeberg.org/api/v1/repos/{c.config['owner']}"
            f"/{c.config['repo']}/statuses/{c.config['sha']}"
        ),
        body=lambda event, payload, c: {
            "state": _state(payload),
            "context": "gradellm",
            "description": headline(event, payload)[:140],
        },
        auth=lambda c: {"Authorization": f"token {c.credentials['access_token']}"},
        required_config=("owner", "repo", "sha"),
        secret_config=("access_token",),
        events=COMPLETED,
    ),
    ApiSink(
        "azure_devops",
        "Azure DevOps",
        endpoint=lambda c: (
            f"https://dev.azure.com/{c.config['organisation']}/{c.config['project']}"
            f"/_apis/git/repositories/{c.config['repo']}/commits/{c.config['sha']}"
            "/statuses?api-version=7.0"
        ),
        body=lambda event, payload, c: {
            "state": "succeeded" if _state(payload) == "success" else "failed",
            "description": headline(event, payload)[:140],
            "context": {"name": "gradellm", "genre": "grading"},
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['access_token']}"},
        required_config=("organisation", "project", "repo", "sha"),
        secret_config=("access_token",),
        events=COMPLETED,
    ),
    ApiSink(
        "sourcehut",
        "SourceHut",
        endpoint=lambda c: "https://meta.sr.ht/query",
        body=lambda event, payload, c: {
            "query": "mutation($body:String!){ createComment(body:$body){ id } }",
            "variables": {"body": headline(event, payload)},
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['access_token']}"},
        secret_config=("access_token",),
        events=COMPLETED,
    ),
    ApiSink(
        "jenkins",
        "Jenkins",
        endpoint=lambda c: (
            f"{c.config['base_url'].rstrip('/')}/job/{c.config['job']}/buildWithParameters"
        ),
        body=lambda event, payload, c: {
            "GRADELLM_EVENT": event,
            "GRADELLM_RUN": str(payload.get("run_id", "")),
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['api_token']}"},
        required_config=("base_url", "job"),
        secret_config=("api_token",),
        events=COMPLETED,
    ),
    ApiSink(
        "buildkite",
        "Buildkite",
        endpoint=lambda c: (
            f"https://api.buildkite.com/v2/organizations/{c.config['organisation']}"
            f"/pipelines/{c.config['pipeline']}/builds"
        ),
        body=lambda event, payload, c: {
            "commit": c.config.get("sha", "HEAD"),
            "branch": c.config.get("branch", "main"),
            "message": headline(event, payload),
            "env": {"GRADELLM_EVENT": event},
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['api_token']}"},
        required_config=("organisation", "pipeline"),
        secret_config=("api_token",),
        events=COMPLETED,
    ),
    ApiSink(
        "circleci",
        "CircleCI",
        endpoint=lambda c: (
            f"https://circleci.com/api/v2/project/{c.config['project_slug']}/pipeline"
        ),
        body=lambda event, payload, c: {
            "branch": c.config.get("branch", "main"),
            "parameters": {"gradellm_event": event},
        },
        auth=lambda c: {"Circle-Token": c.credentials["api_token"]},
        required_config=("project_slug",),
        secret_config=("api_token",),
        events=COMPLETED,
    ),
    WebhookSink("drone", "Drone CI", lambda event, payload: {"event": event, **payload}),
    WebhookSink(
        "woodpecker", "Woodpecker CI", lambda event, payload: {"event": event, **payload}
    ),
    WebhookSink("teamcity", "TeamCity", lambda event, payload: {"event": event, **payload}),
    WebhookSink("bamboo", "Bamboo", lambda event, payload: {"event": event, **payload}),
    WebhookSink("argocd", "Argo Events", lambda event, payload: {"event": event, **payload}),
    WebhookSink(
        "tekton", "Tekton EventListener", lambda event, payload: {"event": event, **payload}
    ),
    WebhookSink(
        "aws_lambda_url", "AWS Lambda URL", lambda event, payload: {"event": event, **payload}
    ),
    WebhookSink(
        "gcp_cloud_function",
        "Google Cloud Function",
        lambda event, payload: {"event": event, **payload},
    ),
    WebhookSink(
        "azure_function",
        "Azure Function",
        lambda event, payload: {"event": event, **payload},
    ),
    WebhookSink(
        "cloudflare_worker",
        "Cloudflare Worker",
        lambda event, payload: {"event": event, **payload},
    ),
    WebhookSink("vercel_hook", "Vercel deploy hook", lambda event, payload: {"event": event}),
    WebhookSink("netlify_hook", "Netlify build hook", lambda event, payload: {"event": event}),
    WebhookSink(
        "supabase", "Supabase function", lambda event, payload: {"event": event, **payload}
    ),
    WebhookSink(
        "appwrite", "Appwrite function", lambda event, payload: {"event": event, **payload}
    ),
    ApiSink(
        "sns",
        "Amazon SNS (HTTP publish)",
        endpoint=lambda c: c.config["publish_url"],
        body=lambda event, payload, c: {
            "TopicArn": c.config["topic_arn"],
            "Subject": headline(event, payload)[:100],
            "Message": json.dumps(payload),
        },
        auth=lambda c: {"Authorization": c.credentials["signed_authorization"]},
        required_config=("publish_url", "topic_arn"),
        secret_config=("signed_authorization",),
    ),
    ApiSink(
        "eventbridge",
        "Amazon EventBridge",
        endpoint=lambda c: c.config["endpoint_url"],
        body=lambda event, payload, c: {
            "Entries": [
                {
                    "Source": "gradellm",
                    "DetailType": event,
                    "Detail": json.dumps(payload),
                    "EventBusName": c.config.get("bus", "default"),
                }
            ]
        },
        auth=lambda c: {"Authorization": c.credentials["signed_authorization"]},
        required_config=("endpoint_url",),
        secret_config=("signed_authorization",),
    ),
    ApiSink(
        "pubsub",
        "Google Pub/Sub",
        endpoint=lambda c: (
            f"https://pubsub.googleapis.com/v1/projects/{c.config['project']}"
            f"/topics/{c.config['topic']}:publish"
        ),
        body=lambda event, payload, c: {
            "messages": [
                {
                    "attributes": {"event": event},
                    "data": base64.b64encode(
                        json.dumps({"event": event, **payload}).encode("utf-8")
                    ).decode("ascii"),
                }
            ]
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['access_token']}"},
        required_config=("project", "topic"),
        secret_config=("access_token",),
    ),
    ApiSink(
        "ably",
        "Ably",
        endpoint=lambda c: f"https://rest.ably.io/channels/{c.config['channel']}/messages",
        body=lambda event, payload, c: {"name": event, "data": payload},
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['api_key']}"},
        required_config=("channel",),
        secret_config=("api_key",),
    ),
    ApiSink(
        "pusher",
        "Pusher Channels",
        endpoint=lambda c: (
            f"https://api-{c.config['cluster']}.pusher.com/apps/{c.config['app_id']}/events"
        ),
        body=lambda event, payload, c: {
            "name": event,
            "channel": c.config["channel"],
            "data": json.dumps(payload),
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['secret']}"},
        required_config=("cluster", "app_id", "channel"),
        secret_config=("secret",),
    ),
    ApiSink(
        "s3_presigned",
        "S3-compatible (pre-signed)",
        endpoint=lambda c: c.config["put_url"],
        body=lambda event, payload, c: {"event": event, **payload},
        auth=lambda c: {},
        required_config=("put_url",),
        method="PUT",
    ),
    ApiSink(
        "azure_blob",
        "Azure Blob (SAS)",
        endpoint=lambda c: c.config["sas_url"],
        body=lambda event, payload, c: {"event": event, **payload},
        auth=lambda c: {"x-ms-blob-type": "BlockBlob"},
        required_config=("sas_url",),
        method="PUT",
    ),
    ApiSink(
        "gcs_signed",
        "Google Cloud Storage (signed)",
        endpoint=lambda c: c.config["put_url"],
        body=lambda event, payload, c: {"event": event, **payload},
        auth=lambda c: {},
        required_config=("put_url",),
        method="PUT",
    ),
    ApiSink(
        "dropbox",
        "Dropbox",
        endpoint=lambda c: "https://content.dropboxapi.com/2/files/upload",
        body=lambda event, payload, c: {"event": event, **payload},
        auth=lambda c: {
            "Authorization": f"Bearer {c.credentials['access_token']}",
            "Dropbox-API-Arg": json.dumps({"path": c.config["path"], "mode": "overwrite"}),
        },
        required_config=("path",),
        secret_config=("access_token",),
    ),
    ApiSink(
        "nextcloud",
        "Nextcloud",
        endpoint=lambda c: f"{c.config['base_url'].rstrip('/')}/{c.config['path'].lstrip('/')}",
        body=lambda event, payload, c: {"event": event, **payload},
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['access_token']}"},
        required_config=("base_url", "path"),
        secret_config=("access_token",),
        method="PUT",
    ),
    ApiSink(
        "box",
        "Box",
        endpoint=lambda c: "https://upload.box.com/api/2.0/files/content",
        body=lambda event, payload, c: {"event": event, **payload},
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['access_token']}"},
        secret_config=("access_token",),
    ),
    ApiSink(
        "onedrive",
        "OneDrive",
        endpoint=lambda c: (
            f"https://graph.microsoft.com/v1.0/me/drive/root:/{c.config['path']}:/content"
        ),
        body=lambda event, payload, c: {"event": event, **payload},
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['access_token']}"},
        required_config=("path",),
        secret_config=("access_token",),
        method="PUT",
    ),
]


def install_dev_connectors() -> list[str]:
    return install(DEV_SPECS)


__all__ = ["DEV_SPECS", "install_dev_connectors"]
