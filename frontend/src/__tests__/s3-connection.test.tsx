import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { SWRConfig } from "swr";
import { afterEach, expect, it, vi } from "vitest";

import { ConnectionEditor } from "@/components/panels/connection-editor";
import { api, type Connection } from "@/lib/api";

const source = {
  name: "s3",
  title: "Object storage (S3-compatible)",
  is_source: true,
  events: [],
  required_config: ["bucket"],
  secret_config: ["access_key_id", "secret_access_key"],
};
const saved = {
  id: "source-1",
  connector: "s3",
  label: "Practice inbox",
  is_active: true,
  credential_keys: source.secret_config,
  config: {
    bucket: "practice-inbox",
    region: "eu-west-1",
    prefix: "week1/",
    endpoint_url: "https://inbox.example.edu:9000",
    default_assignment: "sums",
  },
  capabilities: { installed: true, secret_config: source.secret_config },
  subscribed_events: [],
  assignment_map: {},
  last_synced_at: null,
  last_error: "",
  webhook_path: "",
  created_at: "2026-10-01T00:00:00Z",
  health: {
    syncs_ok: 0,
    syncs_failed: 0,
    inbound_ok: 0,
    inbound_failed: 0,
    outbound_ok: 0,
    outbound_failed: 0,
    deliveries_accepted: 0,
    deliveries_refused: 0,
    window_hours: 24,
  },
} satisfies Connection;

function open(connection?: Connection) {
  render(
    <SWRConfig
      value={{
        provider: () => new Map(),
        revalidateOnMount: false,
        fallback: {
          "/connectors/": { connectors: [source] },
          "/assignments/#settings-list": {
            results: [{ slug: "sums", title: "Integer sums" }],
          },
        },
      }}
    >
      <ConnectionEditor
        open
        initialConnector="s3"
        connection={connection}
        onClose={vi.fn()}
      />
    </SWRConfig>,
  );
}

function enter(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("sends the inbox location separately from both write-only source keys", async () => {
  const create = vi.spyOn(api, "createConnection").mockResolvedValue(saved);
  open();
  enter("Label", saved.label);
  enter("Source bucket", "practice-inbox");
  enter("Region", "eu-west-1");
  enter("Folder prefix", "week1/");
  enter("Default assignment", "sums");
  enter("Access key ID", "example-id");
  const submit = screen.getByRole("button", { name: "Add" });
  expect(submit).toBeDisabled();
  enter("Secret access key", "example-value");
  enter("S3 API endpoint", "https://inbox.example.edu:9000/week1/");
  expect(submit).toBeDisabled();
  expect(screen.getByLabelText("S3 API endpoint")).toHaveAttribute(
    "aria-invalid",
    "true",
  );
  enter("S3 API endpoint", "https://inbox.example.edu:9000");
  fireEvent.click(submit);
  await waitFor(() => expect(create).toHaveBeenCalledOnce());
  expect(create.mock.calls[0][0].config).toEqual(saved.config);
  expect(create.mock.calls[0][0].credentials).toEqual({
    access_key_id: "example-id",
    secret_access_key: "example-value",
  });
});

it("can clear a saved custom endpoint without replacing stored credentials", async () => {
  const update = vi.spyOn(api, "updateConnection").mockResolvedValue(saved);
  open(saved);
  expect(screen.getByLabelText("S3 API endpoint")).toHaveValue(
    saved.config.endpoint_url,
  );
  expect(screen.getByLabelText("Access key ID")).toHaveValue("");
  expect(screen.getByLabelText("Secret access key")).toHaveValue("");
  enter("S3 API endpoint", "");
  enter("Region", "");
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(update).toHaveBeenCalledOnce());
  const [id, patch] = update.mock.calls[0];
  expect(id).toBe(saved.id);
  expect(patch.credentials).toEqual({});
  expect(patch.config).toEqual({
    ...saved.config,
    endpoint_url: "",
    region: "us-east-1",
  });
});
