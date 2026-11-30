import type { ReactNode } from "react";

export function CatalogHeader({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <header className="border-border mb-6 grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-2 border-b pb-5">
      <h1 className="text-foreground text-2xl font-semibold tracking-tight wrap-break-word">
        {title}
      </h1>
      {action && <div className="col-start-2 row-start-1 sm:row-span-2">{action}</div>}
      <p className="text-muted-foreground col-span-2 max-w-xl text-sm leading-relaxed sm:col-span-1">
        {description}
      </p>
    </header>
  );
}
