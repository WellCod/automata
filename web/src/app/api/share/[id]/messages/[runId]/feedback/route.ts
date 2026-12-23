import type { NextRequest } from "next/server";

import { forwardShare } from "@/lib/bff/share";

export async function PUT(
  req: NextRequest,
  ctx: { params: Promise<{ id: string; runId: string }> },
) {
  const { id, runId } = await ctx.params;
  return forwardShare(req, id, { feedbackOf: runId });
}
