/**
 * Aviso de lista cortada pela API, que devolve só os mais recentes e não informa o total.
 * Aparece quando a lista chega ao teto: pode haver mais itens que não estão na tela.
 */
export function LimitNotice({
  count,
  limit,
  children,
}: {
  count: number;
  limit: number;
  children: React.ReactNode;
}) {
  if (count < limit) return null;
  return (
    <p role="note" className="text-muted-foreground px-2 py-2 text-[12px]">
      {children}
    </p>
  );
}
