export async function api(path, { method = "GET", body, ...options } = {}) {
  const response = await fetch(path, {
    ...options,
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: typeof body === "string" || body === undefined ? body : JSON.stringify(body),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail || data?.message;
    throw new Error(typeof detail === "string" ? detail : detail ? JSON.stringify(detail) : "HTTP " + response.status);
  }
  return data;
}
