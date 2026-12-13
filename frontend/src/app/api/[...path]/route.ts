import { type NextRequest } from "next/server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

const HOP_BY_HOP = new Set([
  "connection",
  "keep-alive",
  "proxy-authenticate",
  "proxy-authorization",
  "te",
  "trailer",
  "transfer-encoding",
  "upgrade",
  "content-length",
  "host",
]);

const CLIENT_MUST_NOT_SET = new Set([
  "forwarded",
  "x-forwarded-for",
  "x-forwarded-proto",
  "x-forwarded-host",
  "x-forwarded-port",
  "x-real-ip",
]);

function timeoutMs(): number {
  return Number(process.env.API_TIMEOUT_MS || 120_000);
}

function trustsInboundProxyHeaders(): boolean {
  return (process.env.TRUST_PROXY_HEADERS || "").toLowerCase() === "true";
}

function publicProto(): string {
  return (process.env.PUBLIC_PROTO || "http").replace(":", "");
}

function upstream(): string {
  return (
    process.env.API_UPSTREAM ||
    process.env.API_ORIGIN ||
    process.env.NEXT_PUBLIC_API_URL ||
    "http://127.0.0.1:8000"
  ).replace(/\/+$/, "");
}

function forwarded(request: NextRequest): Headers {
  const out = new Headers();
  request.headers.forEach((value, key) => {
    const name = key.toLowerCase();
    if (HOP_BY_HOP.has(name)) return;
    if (CLIENT_MUST_NOT_SET.has(name) && !trustsInboundProxyHeaders()) return;
    out.set(key, value);
  });

  if (!trustsInboundProxyHeaders()) {
    out.set("x-forwarded-proto", publicProto());
    out.set("x-forwarded-host", new URL(request.url).host);
  }

  return out;
}

async function proxy(request: NextRequest): Promise<Response> {
  if (process.env.NEXT_PUBLIC_SITE_ONLY === "1") {
    return new Response(null, { status: 404 });
  }
  const incoming = new URL(request.url);
  const target = `${upstream()}${incoming.pathname}${incoming.search}`;

  const hasBody = !["GET", "HEAD"].includes(request.method);
  const body = hasBody ? await request.arrayBuffer() : undefined;

  const headers = forwarded(request);
  if (body !== undefined)
    headers.set("content-length", String(body.byteLength));

  const signal = AbortSignal.timeout(timeoutMs());
  const send = () =>
    fetch(target, {
      method: request.method,
      headers,
      body: body && body.byteLength > 0 ? body : undefined,
      redirect: "manual",
      cache: "no-store",
      signal,
    });
  let response: Response;
  try {
    try {
      response = await send();
    } catch (error) {
      const cause = (error as { cause?: { code?: string } })?.cause?.code;
      if (
        hasBody ||
        signal.aborted ||
        !["ECONNRESET", "UND_ERR_SOCKET", "EPIPE"].includes(cause ?? "")
      )
        throw error;
      response = await send();
    }
  } catch (error) {
    console.error("api proxy could not reach %s: %o", upstream(), error);
    return Response.json(
      { detail: "The console could not reach the API." },
      { status: 502 },
    );
  }

  const out = new Headers();
  response.headers.forEach((value, key) => {
    if (!HOP_BY_HOP.has(key.toLowerCase())) out.set(key, value);
  });

  return new Response(response.body, {
    status: response.status,
    statusText: response.statusText,
    headers: out,
  });
}

export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
export const HEAD = proxy;
export const OPTIONS = proxy;
