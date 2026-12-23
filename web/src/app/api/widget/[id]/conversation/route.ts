import type { NextRequest } from "next/server";

import { forwardWidget } from "@/lib/bff/widget";

export async function GET(req: NextRequest, ctx: { params: Promise<{ id: string }> }) {
  return forwardWidget(req, (await ctx.params).id, "conversation");
}
