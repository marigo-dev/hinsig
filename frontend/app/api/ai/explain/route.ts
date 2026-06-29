import { NextRequest, NextResponse } from "next/server";

const API_BASE = process.env.INTERNAL_API_BASE_URL ?? "http://127.0.0.1:8001";

export const dynamic = "force-dynamic";
export const maxDuration = 120;

export async function POST(request: NextRequest) {
  try {
    const body = await request.text();
    const authorization = request.headers.get("authorization");
    const headers: HeadersInit = { "Content-Type": "application/json" };
    if (authorization) headers.Authorization = authorization;

    const response = await fetch(`${API_BASE}/ai/explain`, {
      method: "POST",
      headers,
      body,
      cache: "no-store",
    });
    const text = await response.text();
    let data: unknown;
    try {
      data = JSON.parse(text);
    } catch {
      return NextResponse.json(
        { ok: false, error: "Hinsig AI returned an invalid response" },
        { status: 502 },
      );
    }
    return NextResponse.json(data, { status: response.status });
  } catch {
    return NextResponse.json(
      { ok: false, error: "Hinsig AI request failed" },
      { status: 502 },
    );
  }
}
