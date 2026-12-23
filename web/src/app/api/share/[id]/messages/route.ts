import type { NextRequest } from "next/server";

import { forwardShare } from "@/lib/bff/share";

export async function POST(req: NextRequest, ctx: { params: Promise<{ id: string }> }) {
  return forwardShare(req, (await ctx.params).id, "messages");
}
