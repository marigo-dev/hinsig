import type { NextRequest } from "next/server";

const API_BASE = process.env.INTERNAL_API_BASE_URL ?? "http://127.0.0.1:8001";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  const token = request.cookies.get("hinsig_token")?.value;
  const authorization = request.headers.get("authorization") ?? (token ? `Bearer ${token}` : null);
  const headers = new Headers();
  if (authorization) headers.set("Authorization", authorization);

  try {
    const response = await fetch(`${API_BASE}/reports/export${request.nextUrl.search}`, {
      headers,
      cache: "no-store",
      redirect: "error",
    });
    const responseHeaders = new Headers({ "Cache-Control": "private, no-store" });
    for (const name of ["Content-Type", "Content-Disposition"]) {
      const value = response.headers.get(name);
      if (value) responseHeaders.set(name, value);
    }
    return new Response(response.body, { status: response.status, headers: responseHeaders });
  } catch {
    return Response.json({ detail: "The report service is unavailable." }, { status: 502 });
  }
}
