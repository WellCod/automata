import type { NextRequest } from "next/server";

import { forwardWidget } from "@/lib/bff/widget";

export async function PUT(
  req: NextRequest,
  ctx: { params: Promise<{ id: string; messageId: string }> },
) {
  const { id, messageId } = await ctx.params;
  return forwardWidget(req, id, { feedbackOf: messageId });
}
