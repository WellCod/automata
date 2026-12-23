"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BarChart3,
  Bell,
  BookOpen,
  Bot,
  Brain,
  ChevronDown,
  CircleUserRound,
  FileLock,
  HeartPulse,
  History,
  Inbox,
  KeyRound,
  ListOrdered,
  Lock,
  LockKeyhole,
  LogOut,
  MessagesSquare,
  MonitorSmartphone,
  Plug,
  Search,
  Settings,
  ShieldCheck,
  ShieldHalf,
  Smartphone,
  TrendingUp,
  UserCog,
  UserSearch,
  Users,
  Workflow,
  X,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useId, useState, type ReactNode } from "react";
import { usePendingApprovals } from "@/lib/api/approvals";
import { useMe, type UserRole } from "@/lib/api/users";
import { useInstance } from "@/lib/instance";
import { reportSigningOut } from "@/lib/session";
import { cn } from "@/lib/utils";
import { ThemeToggle } from "./theme";

type NavItem = {
  href: string;
  label: string;
  icon: LucideIcon;
  descendants?: string;
  roles?: readonly UserRole[];
  count?: number;
};

const OWNER = ["owner"] as const;
const OPERATORS = ["owner", "editor"] as const;

const creation: NavItem[] = [
  { href: "/", label: "Agentes", icon: Bot, descendants: "/agents/" },
  { href: "/times", label: "Times", icon: Users, descendants: "/times/" },
  { href: "/workflows", label: "Workflows", icon: Workflow, descendants: "/workflows/" },
  {
    href: "/conhecimento",
    label: "Conhecimento",
    icon: BookOpen,
    descendants: "/conhecimento/",
  },
];

const connections: NavItem[] = [
  { href: "/integracoes", label: "Integrações", icon: Plug, roles: OWNER },
  { href: "/mcp", label: "Servidores MCP", icon: KeyRound },
  { href: "/canais", label: "Canais", icon: Smartphone, roles: OWNER },
];

const security: NavItem[] = [
  { href: "/usuarios", label: "Usuários", icon: UserCog, roles: OWNER },
  { href: "/guardrails", label: "Guardrails", icon: ShieldHalf, roles: OWNER },
  { href: "/chaves", label: "Chaves", icon: LockKeyhole, roles: OWNER },
  { href: "/titulares", label: "Titulares", icon: UserSearch, roles: OWNER },
  { href: "/auditoria", label: "Auditoria", icon: History, roles: OWNER },
];

const account: NavItem[] = [
  { href: "/meus-dados", label: "Meus dados", icon: FileLock },
  { href: "/minhas-memorias", label: "Minhas memórias", icon: Brain },
  { href: "/minhas-sessoes", label: "Minhas sessões", icon: MonitorSmartphone },
  { href: "/trocar-senha", label: "Trocar senha", icon: Lock },
];

export const SIDEBAR_ID = "menu-lateral";

const rowClass =
  "focus-visible:ring-sidebar-ring flex min-h-10 w-full min-w-0 items-center gap-3 rounded-md px-3 text-left text-sm transition-colors focus-visible:ring-2 focus-visible:outline-none focus-visible:ring-inset md:min-h-9";

const idleRowClass = "text-sidebar-foreground hover:bg-sidebar-accent";
const activeRowClass = "bg-sidebar-selected text-sidebar-primary font-semibold";

function matches(item: NavItem, pathname: string) {
  return (
    item.href === pathname || Boolean(item.descendants && pathname.startsWith(item.descendants))
  );
}

function NavList({
  label,
  items,
  pathname,
  onNavigate,
}: {
  label?: string;
  items: NavItem[];
  pathname: string;
  onNavigate?: () => void;
}) {
  if (!items.length) return null;
  return (
    <div>
      {label && <p className="text-muted-foreground px-3 pb-1 text-xs font-medium">{label}</p>}
      <ul className="space-y-0.5">
        {items.map((item) => {
          const Icon = item.icon;
          const active = matches(item, pathname);
          return (
            <li key={item.href}>
              <Link
                href={item.href}
                aria-current={item.href === pathname ? "page" : active ? "location" : undefined}
                onNavigate={onNavigate}
                className={cn(rowClass, "relative", active ? activeRowClass : idleRowClass)}
              >
                {active && (
                  <span
                    aria-hidden
                    className="bg-sidebar-primary absolute top-2 bottom-2 left-0 w-0.5 rounded-full"
                  />
                )}
                <Icon
                  className={cn(
                    "size-4 shrink-0",
                    active ? "text-sidebar-primary" : "text-muted-foreground",
                  )}
                  aria-hidden
                />
                <span className="min-w-0 flex-1">{item.label}</span>
                {!!item.count && (
                  <span className="bg-warning-surface text-warning ml-auto rounded px-1.5 text-xs font-medium tabular-nums">
                    {item.count}
                    <span className="sr-only"> aguardando</span>
                  </span>
                )}
              </Link>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function SidebarDisclosure({
  label,
  icon: Icon,
  activeHref,
  description,
  title,
  action,
  children,
}: {
  label: string;
  icon: LucideIcon;
  activeHref?: string;
  description?: string;
  title?: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  const id = useId();
  const [override, setOverride] = useState<{ activeHref?: string; expanded: boolean }>();
  const expanded =
    override && override.activeHref === activeHref ? override.expanded : !!activeHref;

  return (
    <div>
      <div className="flex items-center gap-1">
        <button
          type="button"
          aria-controls={id}
          aria-expanded={expanded}
          title={title}
          onClick={() => setOverride({ activeHref, expanded: !expanded })}
          className={cn(
            rowClass,
            "flex-1 font-medium",
            description && "py-1.5",
            activeHref && !expanded ? activeRowClass : idleRowClass,
          )}
        >
          <Icon className="text-muted-foreground size-4 shrink-0" aria-hidden />
          <span className="min-w-0 flex-1">
            <span className="block">{label}</span>
            {description && (
              <span className="text-muted-foreground block truncate text-xs font-normal">
                {description}
              </span>
            )}
          </span>
          <ChevronDown
            aria-hidden
            className={cn("text-muted-foreground size-4 shrink-0", expanded && "rotate-180")}
          />
        </button>
        {action}
      </div>
      <div id={id} hidden={!expanded}>
        {children}
      </div>
    </div>
  );
}

// marca da instância (COM-12): o logo vem em data URI, que a CSP aceita
export function BrandMark({ logo }: { logo: string | null }) {
  if (!logo) return <LogoMark />;
  // eslint-disable-next-line @next/next/no-img-element -- data URI, sem otimização do next/image
  return <img src={logo} alt="" className="size-[18px] shrink-0 rounded-sm object-contain" />;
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

export function Sidebar({
  open = false,
  onClose,
  onSearch,
}: {
  open?: boolean;
  onClose?: () => void;
  onSearch?: (button: HTMLButtonElement) => void;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const queryClient = useQueryClient();
  const { data: pending } = usePendingApprovals();
  const { data: me } = useMe();
  const instance = useInstance();
  const { data: health } = useQuery({
    queryKey: ["health"],
    queryFn: async () =>
      (await fetch("/api/health")).json() as Promise<{ panel?: { version?: string } }>,
    staleTime: 10 * 60_000,
  });
  const version = health?.panel?.version;
  const onNavigate = open ? onClose : undefined;
  const canSee = ({ roles }: NavItem) => !roles || (!!me?.role && roles.includes(me.role));

  const operations: NavItem[] = [
    { href: "/operacao", label: "Caixa de entrada", icon: Inbox },
    { href: "/aprovacoes", label: "Aprovações", icon: ShieldCheck, count: pending?.length },
    { href: "/conversas", label: "Conversas", icon: MessagesSquare, roles: OPERATORS },
    { href: "/resultados", label: "Resultados", icon: TrendingUp },
    { href: "/analytics", label: "Analytics", icon: BarChart3 },
    { href: "/alertas", label: "Alertas", icon: Bell, roles: OWNER },
    { href: "/fila", label: "Fila", icon: ListOrdered, roles: OWNER },
    { href: "/instancia", label: "Saúde da instância", icon: HeartPulse, roles: OWNER },
  ];
  const visibleConnections = connections.filter(canSee);
  const visibleSecurity = security.filter(canSee);
  const activeSetting = [...visibleConnections, ...visibleSecurity].find((item) =>
    matches(item, pathname),
  );
  const activeAccount = account.find((item) => matches(item, pathname));

  async function handleLogout() {
    reportSigningOut();
    await fetch("/api/auth/logout", { method: "POST" });
    queryClient.clear();
    router.push("/login");
  }

  return (
    <aside
      id={SIDEBAR_ID}
      role={open ? "dialog" : undefined}
      aria-modal={open || undefined}
      aria-label="Menu"
      className={cn(
        "border-sidebar-border bg-sidebar fixed inset-y-0 left-0 z-30 flex w-(--sidebar-width) max-w-[calc(100vw-2rem)] flex-col border-r md:visible md:translate-x-0",
        open ? "visible translate-x-0" : "invisible -translate-x-full",
      )}
    >
      <div className="border-sidebar-border flex h-14 shrink-0 items-center gap-2 border-b px-3">
        <Link
          href="/"
          onNavigate={onNavigate}
          className="text-sidebar-foreground focus-visible:ring-sidebar-ring flex min-w-0 items-center gap-2.5 rounded-md px-2 py-2 text-sm font-semibold focus-visible:ring-2 focus-visible:outline-none [&>svg]:shrink-0"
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
            className="text-muted-foreground hover:bg-sidebar-accent hover:text-sidebar-foreground focus-visible:ring-sidebar-ring ml-auto flex size-10 shrink-0 items-center justify-center rounded-md focus-visible:ring-2 focus-visible:outline-none md:hidden"
          >
            <X className="size-5" aria-hidden />
          </button>
        )}
      </div>

      <nav
        aria-label="Navegação principal"
        className="min-h-0 flex-1 space-y-5 overflow-y-auto overscroll-contain px-3 py-4"
      >
        {onSearch && (
          <button
            type="button"
            onClick={(event) => onSearch(event.currentTarget)}
            className={cn(
              rowClass,
              "border-sidebar-border text-muted-foreground hover:bg-sidebar-accent hover:text-sidebar-foreground hidden border md:flex",
            )}
          >
            <Search className="size-4 shrink-0" aria-hidden />
            Buscar no painel
          </button>
        )}
        <NavList label="Criação" items={creation} pathname={pathname} onNavigate={onNavigate} />
        <NavList
          label="Operação"
          items={operations.filter(canSee)}
          pathname={pathname}
          onNavigate={onNavigate}
        />
        <div className="border-sidebar-border border-t pt-3">
          <SidebarDisclosure label="Configurações" icon={Settings} activeHref={activeSetting?.href}>
            <div className="border-sidebar-border mt-2 ml-5 space-y-3 border-l pl-1.5">
              <NavList
                label="Conexões"
                items={visibleConnections}
                pathname={pathname}
                onNavigate={onNavigate}
              />
              <NavList
                label="Acesso e segurança"
                items={visibleSecurity}
                pathname={pathname}
                onNavigate={onNavigate}
              />
            </div>
          </SidebarDisclosure>
        </div>
      </nav>

      <div className="border-sidebar-border max-h-[45dvh] shrink-0 overflow-y-auto overscroll-contain border-t px-3 py-2">
        <SidebarDisclosure
          label="Minha conta"
          icon={CircleUserRound}
          activeHref={activeAccount?.href}
          description={me?.email ?? undefined}
          title={
            [me?.email, version && "Versão " + version].filter(Boolean).join(" · ") || undefined
          }
          action={<ThemeToggle />}
        >
          <nav aria-label="Sua conta" className="mt-1">
            <NavList items={account} pathname={pathname} onNavigate={onNavigate} />
            <button
              type="button"
              onClick={() => void handleLogout()}
              className={cn(rowClass, idleRowClass, "mt-0.5")}
            >
              <LogOut className="text-muted-foreground size-4 shrink-0" aria-hidden />
              Sair
            </button>
          </nav>
        </SidebarDisclosure>
      </div>
    </aside>
  );
}
