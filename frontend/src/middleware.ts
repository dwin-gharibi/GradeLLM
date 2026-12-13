import { NextResponse, type NextRequest } from "next/server";

function policy(nonce: string, development: boolean): string {
  const script = development
    ? `'self' 'nonce-${nonce}' 'unsafe-eval'`
    : `'self' 'nonce-${nonce}' 'strict-dynamic'`;

  return [
    "default-src 'self'",
    `script-src ${script}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "media-src 'self' blob:",
    "font-src 'self' data:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
    ...(development ? [] : ["upgrade-insecure-requests"]),
  ].join("; ");
}

export function middleware(request: NextRequest) {
  if (process.env.NEXT_PUBLIC_SITE_ONLY === "1") {
    const path = request.nextUrl.pathname;
    if (
      path !== "/" &&
      !/^\/(?:docs|guides|connectors|brand-icons)(?:\/|$)/.test(path) &&
      !/^\/(?:mark\.svg|icon-(?:192|512)\.png|license\.txt)$/.test(path)
    ) {
      return new NextResponse(null, { status: 404 });
    }
  }
  const nonce = Buffer.from(crypto.randomUUID()).toString("base64");
  const value = policy(nonce, process.env.NODE_ENV !== "production");

  const headers = new Headers(request.headers);
  headers.set("x-nonce", nonce);
  headers.set("content-security-policy", value);

  const response = NextResponse.next({ request: { headers } });
  response.headers.set("content-security-policy", value);
  return response;
}

export const config = {
  matcher: [
    {
      source: "/((?!api|_next/static|_next/image|favicon.ico).*)",
      missing: [
        { type: "header", key: "next-router-prefetch" },
        { type: "header", key: "purpose", value: "prefetch" },
      ],
    },
  ],
};
