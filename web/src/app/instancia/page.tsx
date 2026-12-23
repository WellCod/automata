"use client";

import { InstanceBudgetSection } from "@/components/instance-budget";
import { InstanceHealth } from "@/components/instance-health";
import { InstanceSetup } from "@/components/instance-setup";
import { CatalogHeader } from "@/components/layout/catalog-header";
import { PriceTableSection } from "@/components/price-table";

export default function InstancePage() {
  return (
    <main className="mx-auto w-full max-w-4xl px-4 py-6 sm:px-6">
      <CatalogHeader
        title="Saúde da instância"
        description="O que está funcionando, quanto o mês deve custar e o que falta implantar. Só owners veem esta página, e ela não muda nada no servidor."
      />
      <div className="space-y-4">
        <InstanceHealth />
        <InstanceBudgetSection />
        <PriceTableSection />
        <InstanceSetup />
      </div>
    </main>
  );
}
