import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { GET, POST } from "@/app/api/[...path]/route";

const original = globalThis.fetch;

function request(url: string, init?: RequestInit) {
  return new Request(url, init) as never;
}

describe("the console's API proxy", () => {
  beforeEach(() => {
    delete process.env.API_UPSTREAM;
    delete process.env.API_ORIGIN;
    delete process.env.NEXT_PUBLIC_API_URL;
    delete process.env.TRUST_PROXY_HEADERS;
    delete process.env.PUBLIC_PROTO;
  });

  afterEach(() => {
    globalThis.fetch = original;
    vi.restoreAllMocks();
  });

  it("reads the upstream when the request arrives, not when the image was built", async () => {
    const seen: string[] = [];
    globalThis.fetch = vi.fn(async (url: string | URL | Request) => {
      seen.push(String(url));
      return new Response("{}", { status: 200 });
    }) as never;

    process.env.API_UPSTREAM = "http://api-a:8000";
    await GET(request("http://console/api/v1/runs/"));

    process.env.API_UPSTREAM = "http://api-b:8000";
    await GET(request("http://console/api/v1/runs/"));

    expect(seen).toEqual([
      "http://api-a:8000/api/v1/runs/",
      "http://api-b:8000/api/v1/runs/",
    ]);
  });

  it("keeps the trailing slash Django redirects without", async () => {
    let target = "";
    globalThis.fetch = vi.fn(async (url: string | URL | Request) => {
      target = String(url);
      return new Response("{}", { status: 200 });
    }) as never;

    process.env.API_UPSTREAM = "http://api:8000/";
    await GET(request("http://console/api/v1/runs/?page=2"));

    expect(target).toBe("http://api:8000/api/v1/runs/?page=2");
  });

  it("forwards the body of a write, which is the whole point of a write", async () => {
    let body = "";
    globalThis.fetch = vi.fn(async (_url, init: RequestInit) => {
      body = new TextDecoder().decode(init.body as ArrayBuffer);
      return new Response("{}", { status: 201 });
    }) as never;

    process.env.API_UPSTREAM = "http://api:8000";
    const response = await POST(
      request("http://console/api/v1/members/", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ email: "a@example.edu", role: "viewer" }),
      }),
    );

    expect(response.status).toBe(201);
    expect(JSON.parse(body)).toEqual({
      email: "a@example.edu",
      role: "viewer",
    });
  });

  it("passes the credentials through and strips what must not be forwarded", async () => {
    let headers = new Headers();
    globalThis.fetch = vi.fn(async (_url, init: RequestInit) => {
      headers = new Headers(init.headers);
      return new Response("{}", { status: 200 });
    }) as never;

    process.env.API_UPSTREAM = "http://api:8000";
    await GET(
      request("http://console/api/v1/runs/", {
        headers: {
          authorization: "Bearer glm_test",
          "x-tenant": "demo",
          connection: "keep-alive",
        },
      }),
    );

    expect(headers.get("authorization")).toBe("Bearer glm_test");
    expect(headers.get("x-tenant")).toBe("demo");
    expect(headers.get("connection")).toBeNull();
  });

  it("retries a closed upstream connection for reads and preserves write semantics", async () => {
    const reset = new TypeError("connection closed", {
      cause: { code: "ECONNRESET" },
    });
    const send = vi
      .fn()
      .mockRejectedValueOnce(reset)
      .mockResolvedValueOnce(new Response("OK"));
    globalThis.fetch = send as never;
    expect((await GET(request("http://console/api/v1/runs/"))).status).toBe(
      200,
    );
    send.mockRejectedValueOnce(reset);
    vi.spyOn(console, "error").mockImplementation(() => {});
    expect(
      (await POST(request("http://console/api/v1/runs/", { method: "POST" })))
        .status,
    ).toBe(502);
    expect(send).toHaveBeenCalledTimes(3);
  });

  it("answers a failed hop without naming the address behind it", async () => {
    globalThis.fetch = vi.fn(async () => {
      throw new TypeError("connect ECONNREFUSED 172.18.0.5:8000");
    }) as never;

    process.env.API_UPSTREAM = "http://api:8000";
    const response = await GET(request("http://console/api/v1/runs/"));

    expect(response.status).toBe(502);
    const body = await response.json();
    expect(body.detail).toBe("The console could not reach the API.");
    expect(JSON.stringify(body)).not.toContain("api:8000");
    expect(JSON.stringify(body)).not.toContain("172.18.0.5");
  });

  it("replaces forwarding headers a caller sent for itself", async () => {
    let headers = new Headers();
    globalThis.fetch = vi.fn(async (_url, init: RequestInit) => {
      headers = new Headers(init.headers);
      return new Response("{}", { status: 200 });
    }) as never;

    process.env.API_UPSTREAM = "http://api:8000";
    process.env.PUBLIC_PROTO = "https";
    await GET(
      request("http://console/api/v1/runs/", {
        headers: {
          "x-forwarded-proto": "http",
          "x-forwarded-for": "1.2.3.4",
          "x-real-ip": "9.9.9.9",
          forwarded: "for=6.6.6.6",
          authorization: "Bearer glm_test",
        },
      }),
    );

    expect(headers.get("x-forwarded-for")).toBeNull();
    expect(headers.get("x-real-ip")).toBeNull();
    expect(headers.get("forwarded")).toBeNull();
    expect(headers.get("x-forwarded-proto")).toBe("https");
    expect(headers.get("authorization")).toBe("Bearer glm_test");
  });

  it("passes them through when told something in front already set them", async () => {
    let headers = new Headers();
    globalThis.fetch = vi.fn(async (_url, init: RequestInit) => {
      headers = new Headers(init.headers);
      return new Response("{}", { status: 200 });
    }) as never;

    process.env.API_UPSTREAM = "http://api:8000";
    process.env.TRUST_PROXY_HEADERS = "true";
    await GET(
      request("http://console/api/v1/runs/", {
        headers: {
          "x-forwarded-for": "203.0.113.9",
          "x-forwarded-proto": "https",
        },
      }),
    );

    expect(headers.get("x-forwarded-for")).toBe("203.0.113.9");
    expect(headers.get("x-forwarded-proto")).toBe("https");
  });

  it("hands back the status the API chose, not one of its own", async () => {
    globalThis.fetch = vi.fn(
      async () =>
        new Response(JSON.stringify({ detail: "no" }), { status: 403 }),
    ) as never;

    process.env.API_UPSTREAM = "http://api:8000";
    const response = await GET(request("http://console/api/v1/runs/"));

    expect(response.status).toBe(403);
    expect(await response.json()).toEqual({ detail: "no" });
  });

  it("accepts the older variable names so an existing deployment keeps working", async () => {
    let target = "";
    globalThis.fetch = vi.fn(async (url: string | URL | Request) => {
      target = String(url);
      return new Response("{}", { status: 200 });
    }) as never;

    process.env.API_ORIGIN = "http://legacy:8000";
    await GET(request("http://console/api/v1/runs/"));

    expect(target).toBe("http://legacy:8000/api/v1/runs/");
  });
});
