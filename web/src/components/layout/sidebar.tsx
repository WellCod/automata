"use client";

import { Fragment } from "react";
import { cn } from "@/lib/utils";
import {
  BarChart3,
  Bell,
  Brain,
  BookOpen,
  FileLock,
  History,
  KeyRound,
  Bot,
  ListOrdered,
  Lock,
  MessagesSquare,
  LockKeyhole,
  LogOut,
  Plug,
  ShieldCheck,
  ShieldHalf,
  Smartphone,
  UserCog,
  UserSearch,
  Users,
  Workflow,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { usePendingApprovals } from "@/lib/api/approvals";
import { useMe } from "@/lib/api/users";
import { ThemeToggle } from "./theme";
import { useInstance } from "@/lib/instance";
import { useQuery } from "@tanstack/react-query";

// em grupos: 14 itens numa lista só não se liam (Fase 44)
const navItems = [
  { group: "Construir", href: "/", label: "Agentes", icon: Bot, exact: true },
  { group: "Construir", href: "/times", label: "Times", icon: Users, exact: false },
  { group: "Construir", href: "/workflows", label: "Workflows", icon: Workflow, exact: false },
  {
    group: "Construir",
    href: "/conhecimento",
    label: "Conhecimento",
    icon: BookOpen,
    exact: false,
  },
  { group: "Construir", href: "/mcp", label: "Servidores MCP", icon: Plug, exact: true },
  { group: "Acompanhar", href: "/analytics", label: "Analytics", icon: BarChart3, exact: true },
  { group: "Acompanhar", href: "/aprovacoes", label: "Aprovações", icon: ShieldCheck, exact: true },
  // quem atende: owner e editor (conversations:handle, ADR-0044)
  {
    group: "Acompanhar",
    href: "/conversas",
    label: "Conversas",
    icon: MessagesSquare,
    exact: true,
    hideForViewer: true,
  },
  {
    group: "Acompanhar",
    href: "/alertas",
    label: "Alertas",
    icon: Bell,
    exact: true,
    ownerOnly: true,
  },
  {
    group: "Acompanhar",
    href: "/fila",
    label: "Fila",
    icon: ListOrdered,
    exact: true,
    ownerOnly: true,
  },
  {
    group: "Administração",
    href: "/canais",
    label: "Canais",
    icon: Smartphone,
    exact: true,
    ownerOnly: true,
  },
  {
    group: "Administração",
    href: "/integracoes",
    label: "Integrações",
    icon: KeyRound,
    exact: true,
  },
  {
    group: "Administração",
    href: "/usuarios",
    label: "Usuários",
    icon: UserCog,
    exact: true,
    ownerOnly: true,
  },
  {
    group: "Administração",
    href: "/guardrails",
    label: "Guardrails",
    icon: ShieldHalf,
    exact: true,
    ownerOnly: true,
  },
  {
    group: "Administração",
    href: "/titulares",
    label: "Titulares",
    icon: UserSearch,
    exact: true,
    ownerOnly: true,
  },
  {
    group: "Administração",
    href: "/chaves",
    label: "Chaves",
    icon: LockKeyhole,
    exact: true,
    ownerOnly: true,
  },
  {
    group: "Administração",
    href: "/auditoria",
    label: "Auditoria",
    icon: History,
    exact: true,
    ownerOnly: true,
  },
];

export const SIDEBAR_ID = "menu-lateral";

// marca da instância (COM-12): o logo vem em data URI, que a CSP aceita
export function BrandMark({ logo }: { logo: string | null }) {
  if (!logo) return <LogoMark />;
  // eslint-disable-next-line @next/next/no-img-element -- data URI, sem otimização do next/image
  return <img src={logo} alt="" className="h-[18px] w-[18px] rounded-sm object-contain" />;
}

export function LogoMark() {
  return (
    <svg width="18" height="18" viewBox="0 0 18 18" fill="none" aria-hidden>
      <rect width="18" height="18" rx="4" className="fill-accent-solid" />
      <rect x="4" y="4" width="4" height="4" className="fill-accent-foreground" />
      <rect x="10" y="4" width="4" height="4" className="fill-accent-foreground" />
      <rect x="4" y="10" width="4" height="4" className="fill-accent-foreground" />
      <rect x="10" y="10" width="2" height="2" className="fill-accent-foreground" />
    </svg>
  );
}

export function Sidebar({ open = false, onClose }: { open?: boolean; onClose?: () => void }) {
  const pathname = usePathname();
  const router = useRouter();
  const { data: pending } = usePendingApprovals();
  const { data: me } = useMe();
  const instance = useInstance();
  // versão da imagem em produção (OPS-04); "dev" no build local
  const { data: health } = useQuery({
    queryKey: ["health"],
    queryFn: async () =>
      (await fetch("/api/health")).json() as Promise<{ panel?: { version?: string } }>,
    staleTime: 10 * 60_000,
  });
  const version = health?.panel?.version ?? "";
  // a API recusa quem não é owner; o item só some para não levar a uma página vazia
  const visible = navItems.filter(
    (item) =>
      (!item.ownerOnly || me?.role === "owner") &&
      (!("hideForViewer" in item) || me?.role !== "viewer"),
  );

  async function handleLogout() {
    await fetch("/api/auth/logout", { method: "POST" });
    router.push("/login");
  }

  return (
    <aside
      id={SIDEBAR_ID}
      aria-label="Menu"
      className={cn(
        "border-sidebar-border bg-sidebar fixed inset-y-0 left-0 z-30 flex w-(--sidebar-width) flex-col border-r md:visible md:translate-x-0",
        open ? "visible translate-x-0" : "invisible -translate-x-full",
      )}
    >
      <div className="border-sidebar-border flex h-14 shrink-0 items-center gap-2 border-b px-3">
        <Link
          href="/"
          className="text-foreground focus-visible:ring-ring flex min-w-0 items-center gap-2.5 rounded-md px-1 py-2 text-sm font-semibold focus-visible:ring-2 focus-visible:outline-none [&>svg]:shrink-0"
        >
          <BrandMark logo={instance.app_logo} />
          <span className="truncate">{instance.app_name}</span>
        </Link>
        {onClose && (
          <button
            type="button"
            data-close-menu
            onClick={onClose}
            aria-label="Fechar menu"
            className="text-muted-foreground hover:text-foreground focus-visible:ring-ring/50 ml-auto flex h-8 w-8 items-center justify-center rounded focus-visible:ring-2 focus-visible:outline-none md:hidden"
          >
            <X className="h-4 w-4" />
          </button>
        )}
      </div>

      <nav
        aria-label="Navegação principal"
        className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-3 py-3"
      >
        {visible.map(({ group, href, label, icon: Icon, exact }, index) => {
          const current = pathname === href;
          const active =
            current ||
            (href === "/" && pathname.startsWith("/agents/")) ||
            (!exact && pathname.startsWith(`${href}/`));
          const heading = index === 0 || visible[index - 1].group !== group;
          return (
            <Fragment key={href}>
              {heading && (
                <p className="text-muted-foreground mt-5 mb-1 px-2.5 text-xs font-medium first:mt-0">
                  {group}
                </p>
              )}
              <Link
                href={href}
                aria-current={current ? "page" : active ? "location" : undefined}
                onClick={open ? onClose : undefined}
                className={cn(
                  "focus-visible:ring-ring flex min-h-9 items-center gap-2.5 rounded-md px-2.5 text-[13px] transition-colors focus-visible:ring-2 focus-visible:outline-none focus-visible:ring-inset",
                  active
                    ? "bg-accent/10 text-accent font-semibold"
                    : "text-muted-foreground hover:bg-sidebar-accent hover:text-foreground",
                )}
              >
                <Icon className="size-4 shrink-0" aria-hidden />
                {label}
                {href === "/aprovacoes" && pending && pending.length > 0 && (
                  <span
                    className="ml-auto rounded border border-amber-500/50 px-1.5 text-[11px] text-amber-600 dark:text-amber-400"
                    aria-label={`${pending.length} aguardando`}
                  >
                    {pending.length}
                  </span>
                )}
              </Link>
            </Fragment>
          );
        })}
      </nav>

      {/* páginas pessoais com nome: o ícone sozinho não se achava (Fase 44) */}
      <nav
        aria-label="Sua conta"
        className="border-sidebar-border flex flex-col border-t px-4 py-2"
      >
        <Link
          href="/meus-dados"
          className={cn(
            "flex h-7 items-center gap-2 text-[12px] transition-colors",
            pathname === "/meus-dados"
              ? "text-accent"
              : "text-muted-foreground hover:text-foreground",
          )}
        >
          <FileLock className="h-3.5 w-3.5" aria-hidden />
          Meus dados
        </Link>
        <Link
          href="/minhas-memorias"
          className={cn(
            "flex h-7 items-center gap-2 text-[12px] transition-colors",
            pathname === "/minhas-memorias"
              ? "text-accent"
              : "text-muted-foreground hover:text-foreground",
          )}
        >
          <Brain className="h-3.5 w-3.5" aria-hidden />
          Minhas memórias
        </Link>
        <Link
          href="/trocar-senha"
          className="text-muted-foreground hover:text-foreground flex h-7 items-center gap-2 text-[12px] transition-colors"
        >
          <Lock className="h-3.5 w-3.5" aria-hidden />
          Trocar senha
        </Link>
      </nav>
      <div className="border-sidebar-border flex items-center justify-between border-t px-3 py-2">
        <span
          className="text-muted-foreground min-w-0 truncate text-[11px]"
          title={[me?.email, version && `versão ${version}`].filter(Boolean).join(" · ")}
        >
          {me?.email ?? version}
        </span>
        <div className="flex items-center gap-1">
          <ThemeToggle />
          <button
            type="button"
            onClick={() => void handleLogout()}
            aria-label="Sair"
            className="text-muted-foreground hover:border-border hover:text-foreground focus-visible:ring-ring/50 flex h-6 w-6 items-center justify-center rounded border border-transparent transition-colors focus-visible:ring-2 focus-visible:outline-none"
          >
            <LogOut className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </aside>
  );
}
