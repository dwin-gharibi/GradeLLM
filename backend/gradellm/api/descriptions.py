from __future__ import annotations

OPERATION_DESCRIPTIONS: dict[str, str] = {
    "auth_options_retrieve": ("Available registration and sign-in methods for this console."),
    "auth_password_change_create": (
        "Change a password while signed in, proving the current one first.\n"
        "\n"
        "Requiring the current password is what stops a borrowed session - an\n"
        "unlocked laptop, a stolen token - from becoming a permanent one.\n"
    ),
    "auth_password_reset_confirm_create": ("Spend a reset token once.\n"),
    "auth_password_reset_create": (
        "Send a reset link, and say nothing about whether the address was known.\n"
    ),
    "auth_signup_create": (
        "Create an account, a tenant, and the ownership that ties them together.\n"
    ),
    "auth_token_create": (
        "Takes a set of user credentials and returns an access and refresh JSON web\n"
        "token pair to prove the authentication of those credentials.\n"
    ),
    "auth_token_refresh_create": (
        "Takes a refresh type JSON web token and returns an access type JSON web\n"
        "token if the refresh token is valid.\n"
    ),
    "v1_analytics_judges_retrieve": (
        "How each judge is tracking against the instructors who corrected it.\n"
        "\n"
        "Separate from the main analytics payload because it is per-judge rather\n"
        "than per-cohort, and because a tenant with a hundred judges should not pay\n"
        "for that join on every dashboard load.\n"
    ),
    "v1_api_keys_create": (
        "Service-account credentials, and the one moment their secret exists.\n"
    ),
    "v1_api_keys_destroy": (
        "Revoke rather than delete.\n"
        "\n"
        'A deleted key takes its audit trail with it, and "which credential did\n'
        'that" is exactly the question asked after an incident.\n'
    ),
    "v1_api_keys_list": (
        "Service-account credentials, and the one moment their secret exists.\n"
    ),
    "v1_api_keys_retrieve": (
        "Service-account credentials, and the one moment their secret exists.\n"
    ),
    "v1_api_keys_rotate_create": (
        "Replace the secret in place, keeping the key's identity.\n"
        "\n"
        "In place because the record is what everything points at - its spend\n"
        "history, its audit trail. A replacement row would leave all of that\n"
        "attached to a dead key.\n"
    ),
    "v1_assignments_create": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_assignments_destroy": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_assignments_grading_options_retrieve": (
        "Resolve panel limits and available suites for the exact rubric version."
    ),
    "v1_assignments_list": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_assignments_partial_update": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_assignments_retrieve": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_assignments_update": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_audit_actions_retrieve": (
        "Every action name in this tenant's log, with how often it occurs.\n"
        "\n"
        "So a filter offers what is actually there rather than a list somebody\n"
        "wrote down once - a new audited action appears here the first time it\n"
        "happens, without a release.\n"
    ),
    "v1_audit_list": (
        "The record of who changed what.\n"
        "\n"
        "Written from a dozen places since the beginning and readable from none of\n"
        "them, which made it a compliance artefact rather than a tool. An audit log\n"
        'nobody can read does not answer "who released that grade" or "when did the\n'
        'judge panel change", which are the two questions it exists for.\n'
        "\n"
        "Read-only by construction and by intent: the model has no update path, and\n"
        "an audit trail that can be edited is not one.\n"
    ),
    "v1_audit_retrieve": (
        "The record of who changed what.\n"
        "\n"
        "Written from a dozen places since the beginning and readable from none of\n"
        "them, which made it a compliance artefact rather than a tool. An audit log\n"
        'nobody can read does not answer "who released that grade" or "when did the\n'
        'judge panel change", which are the two questions it exists for.\n'
        "\n"
        "Read-only by construction and by intent: the model has no update path, and\n"
        "an audit trail that can be edited is not one.\n"
    ),
    "v1_capabilities_retrieve": (
        "What this deployment can actually do.\n"
        "\n"
        "Surfaces which workers, judges and media engines are installed and\n"
        "available, so an operator can see at a glance why (say) handwriting is not\n"
        "being recognised rather than discovering it from an empty report.\n"
    ),
    "v1_configuration_config_assignments_destroy": ("The narrowest layer of the chain.\n"),
    "v1_configuration_config_assignments_update": ("The narrowest layer of the chain.\n"),
    "v1_configuration_config_partial_update": (
        "Change part of the configuration and leave the rest alone.\n"
        "\n"
        "PUT replaces the tenant's whole layer, which is correct and is also how\n"
        "somebody deletes the privacy settings they did not know were there.\n"
    ),
    "v1_configuration_config_retrieve": (
        "Read the resolved configuration, or save a new version of it.\n"
    ),
    "v1_configuration_config_update": (
        "Read the resolved configuration, or save a new version of it.\n"
    ),
    "v1_configuration_config_validate_create": ("Check a configuration without saving it.\n"),
    "v1_configuration_flags_create": (
        "Pin, unpin or kill one flag.\n"
        "\n"
        "The kill switch and the rollout are deployment-level, so they need staff\n"
        "rights; a tenant administrator may only pin their own tenant.\n"
    ),
    "v1_configuration_flags_retrieve": (
        "What every declared flag evaluates to for this tenant.\n"
    ),
    "v1_configuration_policy_preview_create": (
        "What policy would do with a run, without doing it.\n"
    ),
    "v1_configuration_retention_create": (
        "What the retention windows cover, and - on POST - acting on them.\n"
    ),
    "v1_configuration_retention_retrieve": (
        "What the retention windows cover, and - on POST - acting on them.\n"
    ),
    "v1_configuration_rubrics_dry_run_create": (
        "Grade a sample submission and report what evidence would be missing.\n"
    ),
    "v1_configuration_rubrics_validate_create": (
        "Validate a stored rubric, or an authored document, before it grades.\n"
    ),
    "v1_configuration_rubrics_validate_create_2": (
        "Validate a stored rubric, or an authored document, before it grades.\n"
    ),
    "v1_configuration_rubrics_validate_retrieve": (
        "Validate a stored rubric, or an authored document, before it grades.\n"
    ),
    "v1_configuration_rubrics_validate_retrieve_2": (
        "Validate a stored rubric, or an authored document, before it grades.\n"
    ),
    "v1_connections_activity_retrieve": (
        "Recent syncs and inbound deliveries for one connection.\n"
        "\n"
        'Both in one response because the question - "is this working?" - is\n'
        "answered by looking at them together: a poller that stopped and a\n"
        "webhook that is being refused look identical from the outside, and the\n"
        "fix is different.\n"
    ),
    "v1_connections_create": (
        "Create, then answer with the read shape.\n"
        "\n"
        "The write serializer accepts a credential; echoing it back is the one\n"
        "thing this endpoint must never do, so the response is rebuilt from the\n"
        "read serializer rather than from the validated input.\n"
    ),
    "v1_connections_destroy": (
        "A tenant's connections: the history an incident needs, and the edit it leads to.\n"
        "\n"
        "Read and write in one viewset rather than two, because the thing an\n"
        'operator does after seeing "47 refused deliveries" is fix the connection,\n'
        "and splitting that across two resources would mean two ids to correlate.\n"
        "The permission, not the resource, is what separates them.\n"
    ),
    "v1_connections_list": (
        "A tenant's connections: the history an incident needs, and the edit it leads to.\n"
        "\n"
        "Read and write in one viewset rather than two, because the thing an\n"
        'operator does after seeing "47 refused deliveries" is fix the connection,\n'
        "and splitting that across two resources would mean two ids to correlate.\n"
        "The permission, not the resource, is what separates them.\n"
    ),
    "v1_connections_partial_update": (
        "A tenant's connections: the history an incident needs, and the edit it leads to.\n"
        "\n"
        "Read and write in one viewset rather than two, because the thing an\n"
        'operator does after seeing "47 refused deliveries" is fix the connection,\n'
        "and splitting that across two resources would mean two ids to correlate.\n"
        "The permission, not the resource, is what separates them.\n"
    ),
    "v1_connections_retrieve": (
        "A tenant's connections: the history an incident needs, and the edit it leads to.\n"
        "\n"
        "Read and write in one viewset rather than two, because the thing an\n"
        'operator does after seeing "47 refused deliveries" is fix the connection,\n'
        "and splitting that across two resources would mean two ids to correlate.\n"
        "The permission, not the resource, is what separates them.\n"
    ),
    "v1_connections_sync_create": (
        "Poll this connection now rather than at its next scheduled run.\n"
    ),
    "v1_connections_test_create": (
        "Check a connection without waiting for the next poll.\n"
        "\n"
        "Static checks first - is the connector installed, is its required\n"
        "config complete - because those are the failures a live probe would\n"
        "report as an unhelpful exception.  Only then does it talk to the\n"
        "platform, and only for a source: a sink test would deliver a real\n"
        "grade to a real learner, which is not a thing to do from a settings\n"
        "screen.\n"
    ),
    "v1_connections_update": (
        "A tenant's connections: the history an incident needs, and the edit it leads to.\n"
        "\n"
        "Read and write in one viewset rather than two, because the thing an\n"
        'operator does after seeing "47 refused deliveries" is fix the connection,\n'
        "and splitting that across two resources would mean two ids to correlate.\n"
        "The permission, not the resource, is what separates them.\n"
    ),
    "v1_connectors_retrieve": (
        "What this deployment can connect to, and what each one needs.\n"
        "\n"
        "The console renders its connection form from this rather than from a table\n"
        "it keeps in the frontend: a connector added to the backend should appear in\n"
        "the UI without a matching frontend release, and a required key that only\n"
        "the backend knows about is exactly the kind of thing that otherwise gets\n"
        "forgotten.\n"
    ),
    "v1_export_jobs_create": ("Create, poll and re-issue a link for a bulk export.\n"),
    "v1_export_jobs_link_retrieve": ("Mint a fresh signed download link for a finished job.\n"),
    "v1_export_jobs_list": ("Create, poll and re-issue a link for a bulk export.\n"),
    "v1_export_jobs_retrieve": ("Create, poll and re-issue a link for a bulk export.\n"),
    "v1_exports_assignments_retrieve": (
        "A whole assignment's gradebook, rendered synchronously.\n"
        "\n"
        "Bounded on purpose: past a few hundred runs this becomes a job.  The limit\n"
        "is a guard rail rather than a policy - a caller who hits it is told to use\n"
        "the job endpoint instead of being handed a slow request.\n"
    ),
    "v1_exports_download_retrieve": (
        "Serve an archive to the bearer of a valid, unexpired token.\n"
    ),
    "v1_exports_formats_retrieve": (
        "What this deployment can export, including plugin-registered formats.\n"
    ),
    "v1_exports_runs_retrieve": ("One run, one format: report or evidence trail.\n"),
    "v1_gateway_health_retrieve": (
        "Per-deployment credential, cooldown, success rate, p95 and last error.\n"
    ),
    "v1_graders_create": ("Reviewers this tenant has defined for itself.\n"),
    "v1_graders_destroy": ("Reviewers this tenant has defined for itself.\n"),
    "v1_graders_list": ("Reviewers this tenant has defined for itself.\n"),
    "v1_graders_partial_update": ("Reviewers this tenant has defined for itself.\n"),
    "v1_graders_preview_retrieve": (
        "Exactly what the harness would hand this agent, without running it.\n"
        "\n"
        "Assembled from the same code path the harness uses, so it cannot drift\n"
        "into being a plausible-looking approximation.\n"
    ),
    "v1_graders_retrieve": ("Reviewers this tenant has defined for itself.\n"),
    "v1_graders_update": ("Reviewers this tenant has defined for itself.\n"),
    "v1_health_live_retrieve": (
        "Is this process wedged?\n"
        "\n"
        "Deliberately checks nothing but itself.  A liveness probe that touches the\n"
        "database restarts every pod in the fleet when the database hiccups, turning\n"
        "a recoverable dependency blip into a full outage - and restarting a healthy\n"
        "process has never once fixed a database.\n"
    ),
    "v1_health_ready_retrieve": (
        "Can this process serve traffic right now?\n"
        "\n"
        "Checks the dependencies a request actually needs.  Failing here removes the\n"
        "pod from the load balancer without killing it, so it rejoins by itself when\n"
        "the dependency recovers.\n"
    ),
    "v1_health_retrieve": ("Backwards-compatible alias for the readiness check.\n"),
    "v1_learners_create": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_learners_destroy": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_learners_list": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_learners_partial_update": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_learners_portfolio_retrieve": (
        "Longitudinal view of one learner across every submission.\n"
    ),
    "v1_learners_retrieve": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_learners_update": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_me_retrieve": (
        "Who the caller is, and which tenants they may act in.\n"
        "\n"
        "The console needs this before it can render anything: a user in three\n"
        "tenants has to pick one, and a service account is pinned to exactly one.\n"
        "Returning it in a single call avoids a sign-in that succeeds and then lands\n"
        "on a page of permission errors.\n"
    ),
    "v1_members_create": ("Who belongs to this tenant and what they may do.\n"),
    "v1_members_destroy": ("Who belongs to this tenant and what they may do.\n"),
    "v1_members_list": ("Who belongs to this tenant and what they may do.\n"),
    "v1_members_partial_update": ("Who belongs to this tenant and what they may do.\n"),
    "v1_members_retrieve": ("Who belongs to this tenant and what they may do.\n"),
    "v1_members_update": ("Who belongs to this tenant and what they may do.\n"),
    "v1_metrics_retrieve": (
        "Prometheus exposition.\n"
        "\n"
        "Unauthenticated because a scrape happens before any credential exists, and\n"
        "because the numbers here are aggregate by construction - no tenant, learner\n"
        "or run appears in a label. The NetworkPolicy is what restricts who can\n"
        "reach it; see infra/helm.\n"
    ),
    "v1_notifications_list": (
        "The feed: newest first, filterable by read state and event type.\n"
    ),
    "v1_notifications_preferences_retrieve": (
        "Read or replace this user's delivery preferences.\n"
        "\n"
        "PUT takes the whole set rather than one entry, because the preferences\n"
        "screen is a table of switches saved together, and a per-entry endpoint\n"
        "would make a half-saved table a state the client can reach.\n"
    ),
    "v1_notifications_preferences_update": (
        "Read or replace this user's delivery preferences.\n"
        "\n"
        "PUT takes the whole set rather than one entry, because the preferences\n"
        "screen is a table of switches saved together, and a per-entry endpoint\n"
        "would make a half-saved table a state the client can reach.\n"
    ),
    "v1_notifications_read_all_create": ("Mark everything this caller can see read.\n"),
    "v1_notifications_read_create": (
        "Mark one notification read.  Idempotent; another tenant's is a 404.\n"
    ),
    "v1_notifications_summary_retrieve": (
        "Unread counts by severity - the endpoint the bell badge polls.\n"
    ),
    "v1_review_queue_retrieve": (
        "Runs waiting on a human.\n"
        "\n"
        "Ordered by confidence ascending: the least certain grade is the one where a\n"
        "reviewer's time buys the most accuracy.\n"
    ),
    "v1_roles_retrieve": (
        "What each role can do, from the table that actually decides it.\n"
        "\n"
        "Read from `ROLE_PERMISSIONS` rather than described in the frontend, so the\n"
        "screen explaining a choice cannot drift from the code enforcing it.\n"
    ),
    "v1_rubrics_create": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_rubrics_destroy": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_rubrics_list": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_rubrics_partial_update": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_rubrics_retrieve": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_rubrics_update": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_rubrics_versions_create": ("Create the next version of this rubric.\n"),
    "v1_rule_sets_create": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_rule_sets_destroy": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_rule_sets_dry_run_create": (
        "Evaluate this rule set against ad-hoc facts.\n"
        "\n"
        "Lets an instructor test a rule before it affects anyone's grade.\n"
    ),
    "v1_rule_sets_list": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_rule_sets_partial_update": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_rule_sets_preview_create": (
        "Evaluate unsaved edits with the same compiler used when saving."
    ),
    "v1_rule_sets_retrieve": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_rule_sets_update": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_runs_bulk_create": ("Apply one action to many runs, reporting on each separately.\n"),
    "v1_runs_cancel_create": ("Stop an in-flight run, as far as stopping is possible.\n"),
    "v1_runs_create": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_runs_estimate_retrieve": (
        "What an action would cost this tenant, and how long it would take.\n"
    ),
    "v1_runs_evidence_keys_retrieve": (
        "Look up current evidence keys across runs without exposing case data."
    ),
    "v1_runs_evidence_retrieve": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_runs_hold_create": ("Send a released grade back to the review queue.\n"),
    "v1_runs_integrity_findings_retrieve": (
        "Read one bounded assignment window without one HTTP request per run."
    ),
    "v1_runs_judge_arena_retrieve": (
        "Per-criterion judge agreement, and where they diverged most.\n"
    ),
    "v1_runs_list": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_runs_override_create": ("Record an instructor's correction to one criterion score.\n"),
    "v1_runs_plan_retrieve": (
        "The execution plan for this run - inspectable before it executes.\n"
    ),
    "v1_runs_rejudge_create": (
        "Re-ask the judges, keeping the deterministic evidence as it is.\n"
    ),
    "v1_runs_release_create": ("Publish a grade that was held for review.\n"),
    "v1_runs_replay_create": (
        "Re-run under the original configuration - Digital Twin Replay.\n"
    ),
    "v1_runs_report_retrieve": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_runs_requeue_create": ("Start a fresh run for the same submission and rubric.\n"),
    "v1_runs_retrieve": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_runs_steps_retrieve": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_runs_timeline_retrieve": (
        "Every observation in order - the audit trail behind the grade.\n"
    ),
    "v1_skills_retrieve": (
        "The tool bundles a profile can be granted, and what each really is.\n"
        "\n"
        "Read from the same table that flattens skills into tools, so the screen\n"
        "where somebody decides whether a reviewer may run a stranger's code cannot\n"
        "describe it differently from the code that grants it.\n"
    ),
    "v1_spend_forecast_retrieve": (
        "Where this window's spend is heading, and how much to trust that.\n"
    ),
    "v1_spend_keys_create": (
        "CRUD for virtual keys.\n"
        "\n"
        "``DELETE`` revokes rather than deletes.  A key's ledger rows have to outlive\n"
        "it - an invoice is reconciled after the credential is gone - and a delete\n"
        "that took the history with it would make the ledger unauditable.  The\n"
        "response is still 204, because from the caller's point of view the key is\n"
        "gone: it no longer authenticates and no longer spends.\n"
    ),
    "v1_spend_keys_destroy": (
        "CRUD for virtual keys.\n"
        "\n"
        "``DELETE`` revokes rather than deletes.  A key's ledger rows have to outlive\n"
        "it - an invoice is reconciled after the credential is gone - and a delete\n"
        "that took the history with it would make the ledger unauditable.  The\n"
        "response is still 204, because from the caller's point of view the key is\n"
        "gone: it no longer authenticates and no longer spends.\n"
    ),
    "v1_spend_keys_list": (
        "CRUD for virtual keys.\n"
        "\n"
        "``DELETE`` revokes rather than deletes.  A key's ledger rows have to outlive\n"
        "it - an invoice is reconciled after the credential is gone - and a delete\n"
        "that took the history with it would make the ledger unauditable.  The\n"
        "response is still 204, because from the caller's point of view the key is\n"
        "gone: it no longer authenticates and no longer spends.\n"
    ),
    "v1_spend_keys_partial_update": (
        "CRUD for virtual keys.\n"
        "\n"
        "``DELETE`` revokes rather than deletes.  A key's ledger rows have to outlive\n"
        "it - an invoice is reconciled after the credential is gone - and a delete\n"
        "that took the history with it would make the ledger unauditable.  The\n"
        "response is still 204, because from the caller's point of view the key is\n"
        "gone: it no longer authenticates and no longer spends.\n"
    ),
    "v1_spend_keys_retrieve": (
        "CRUD for virtual keys.\n"
        "\n"
        "``DELETE`` revokes rather than deletes.  A key's ledger rows have to outlive\n"
        "it - an invoice is reconciled after the credential is gone - and a delete\n"
        "that took the history with it would make the ledger unauditable.  The\n"
        "response is still 204, because from the caller's point of view the key is\n"
        "gone: it no longer authenticates and no longer spends.\n"
    ),
    "v1_spend_keys_rotate_create": (
        "Issue a new secret for this key, keeping its policy and its history.\n"
        "\n"
        "There is no overlap window: the previous secret stops working the\n"
        "moment this returns, and the reply is the only place the new one\n"
        "appears.\n"
    ),
    "v1_spend_keys_update": (
        "CRUD for virtual keys.\n"
        "\n"
        "``DELETE`` revokes rather than deletes.  A key's ledger rows have to outlive\n"
        "it - an invoice is reconciled after the credential is gone - and a delete\n"
        "that took the history with it would make the ledger unauditable.  The\n"
        "response is still 204, because from the caller's point of view the key is\n"
        "gone: it no longer authenticates and no longer spends.\n"
    ),
    "v1_spend_ledger_list": ("One row per model call, newest first.\n"),
    "v1_spend_model_groups_retrieve": (
        "The model groups a key's allow-list may name, and what is in each.\n"
    ),
    "v1_spend_summary_retrieve": (
        "Totals by key, by model group and by judge for one window.\n"
    ),
    "v1_stats_retrieve": ("Headline counters for the dashboard.\n"),
    "v1_submissions_assets_preview_retrieve": (
        "Return one bounded, inert text preview to an authorized grader."
    ),
    "v1_submissions_create": (
        "Submission gateway: accepts multipart uploads and inline payloads.\n"
    ),
    "v1_submissions_destroy": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_submissions_list": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_submissions_partial_update": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_submissions_retrieve": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_submissions_update": (
        "Base viewset that never leaks across tenants.\n"
        "\n"
        "Scoping lives here rather than in each viewset so a new endpoint cannot\n"
        "forget it - the failure mode would be silent and severe.\n"
    ),
    "v1_webhooks_create": (
        "Accept, refuse or deduplicate one push from an external platform.\n"
    ),
}

__all__ = ["OPERATION_DESCRIPTIONS"]
