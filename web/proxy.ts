import { type NextRequest, NextResponse } from "next/server";

const BACKEND = process.env.BACKEND_URL || "http://127.0.0.1:8000";

export const config = { matcher: "/api/:path*" };

/**
 * Pass every /api request on to the backend. The browser only talks to this site, so the visitor cookie stays on one site.
 * The secret tells the backend that the request comes from this page. A visitor cannot see it or send another one.
 */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const address = new URL(pathname + search, BACKEND);
  const headers = new Headers(request.headers);
  headers.set("host", address.host);
  headers.set("x-page-secret", process.env.PAGE_SECRET ?? "");
  return NextResponse.rewrite(address, { request: { headers } });
}
