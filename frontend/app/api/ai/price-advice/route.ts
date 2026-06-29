import { NextRequest, NextResponse } from "next/server";

const API_BASE = process.env.INTERNAL_API_BASE_URL ?? "http://127.0.0.1:8001";

export const dynamic = "force-dynamic";
export const maxDuration = 120;

export async function GET(request: NextRequest) {
  try {
    const query = request.nextUrl.searchParams.toString();
    const authorization = request.headers.get("authorization");
    const headers: HeadersInit = {};
    if (authorization) headers.Authorization = authorization;

    const response = await fetch(`${API_BASE}/ai/price-advice${query ? `?${query}` : ""}`, {
      headers,
      cache: "no-store",
    });
    const text = await response.text();
    try {
      return NextResponse.json(JSON.parse(text), { status: response.status });
    } catch {
      return NextResponse.json(
        { ok: false, error: "Hinsig AI returned an invalid response" },
        { status: 502 },
      );
    }
  } catch {
    return NextResponse.json(
      { ok: false, error: "Hinsig AI request failed" },
      { status: 502 },
    );
  }
}
