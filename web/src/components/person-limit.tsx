import { useId } from "react";
import { formatUsd } from "@/components/budget-section";

type Audience = "integration" | "channel";

const HINT: Record<Audience, string> = {
  integration:
    "Vale para cada usuário final que o sistema informa no run. Chamadas sem usuário final, e as " +
    "do MCP, dividem um limite só. Cada pessoa que passa do limite é barrada até o mês virar.",
  channel:
    "Vale para cada pessoa que escreve no canal. Quem passa do limite recebe um aviso, sem " +
    "valores, até o mês virar.",
};

/** Limite mensal único para todas as pessoas de uma integração ou canal (ADR-0065). */
export function PersonLimitField({
  audience,
  value,
  onChange,
  className,
}: {
  audience: Audience;
  value: string;
  onChange: (value: string) => void;
  className: string;
}) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-foreground text-[13px] font-medium">
        Limite por pessoa no mês, em US$
      </label>
      <input
        id={id}
        inputMode="decimal"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder="sem limite"
        aria-describedby={`${id}-hint`}
        className={className}
      />
      <p id={`${id}-hint`} className="text-muted-foreground text-[11px]">
        {HINT[audience]}
      </p>
    </div>
  );
}

export function PersonLimitText({ value }: { value: number | null | undefined }) {
  if (value == null) return null;
  return (
    <span className="text-muted-foreground text-[13px]">
      Limite por pessoa: {formatUsd(value)} no mês
    </span>
  );
}
