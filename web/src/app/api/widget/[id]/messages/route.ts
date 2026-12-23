import type { NextRequest } from "next/server";

import { forwardWidget } from "@/lib/bff/widget";

export async function POST(req: NextRequest, ctx: { params: Promise<{ id: string }> }) {
  return forwardWidget(req, (await ctx.params).id, "messages");
}
