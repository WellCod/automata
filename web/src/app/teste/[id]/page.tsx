import type { Metadata } from "next";

import { ShareChat } from "@/components/share-chat";

// link de teste (ADR-0059): quem tem o endereço conversa; buscador não guarda a página
export const metadata: Metadata = {
  description: "Conversa de teste",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

export default async function SharePage({ params }: { params: Promise<{ id: string }> }) {
  return <ShareChat linkId={(await params).id} />;
}
