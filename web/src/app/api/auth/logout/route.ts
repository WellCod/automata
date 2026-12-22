import { NextRequest, NextResponse } from "next/server";

import { clientIp } from "@/lib/bff/client-ip";

const API_URL = process.env.AUTOMATA_API_URL ?? "http://localhost:8000";

export async function POST(req: NextRequest) {
  const token = req.cookies.get("automata_token")?.value;
  if (token) {
    // Revoga o jti na API; se ela estiver fora, o cookie sai mesmo assim e o
    // token expira sozinho
    const headers: Record<string, string> = { Authorization: `Bearer ${token}` };
    const ip = clientIp(req);
    if (ip) headers["X-Forwarded-For"] = ip;
    try {
      await fetch(`${API_URL}/api/v1/auth/logout`, {
        method: "POST",
        headers,
      });
    } catch {}
  }

  const response = NextResponse.json({ ok: true });
  response.cookies.delete("automata_token");
  return response;
}
