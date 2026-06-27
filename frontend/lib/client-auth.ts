export function authHeaders(extra?: HeadersInit): HeadersInit {
  const headers = new Headers(extra);
  if (typeof window !== "undefined") {
    const token = window.localStorage.getItem("hinsig_token");
    if (token) headers.set("Authorization", `Bearer ${token}`);
  }
  return headers;
}
