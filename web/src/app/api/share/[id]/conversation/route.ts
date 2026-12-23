import type { NextRequest } from "next/server";

import { forwardShare } from "@/lib/bff/share";

export async function GET(req: NextRequest, ctx: { params: Promise<{ id: string }> }) {
  return forwardShare(req, (await ctx.params).id, "conversation");
}
