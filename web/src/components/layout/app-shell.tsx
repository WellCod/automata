"use client";

import { Menu, Search } from "lucide-react";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { SessionDialog } from "@/components/session-dialog";
import { useInstance } from "@/lib/instance";
import { useSessionRenewal } from "@/lib/session-renewal";
import { GlobalSearch } from "./global-search";
import { PageTitle } from "./page-title";
import { BrandMark, Sidebar, SIDEBAR_ID } from "./sidebar";

const BARE_PAGES = ["/login", "/trocar-senha", "/esqueci-senha", "/redefinir-senha", "/convite"];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  // login, senha provisória, recuperação, convite e link de teste abrem sem a barra lateral
  const withSidebar = !BARE_PAGES.includes(pathname) && !pathname.startsWith("/teste/");
  return (
    <>
      <PageTitle pathname={pathname} />
      {withSidebar ? (
        <WorkspaceShell pathname={pathname}>{children}</WorkspaceShell>
      ) : (
        <div className="min-h-full flex-1">{children}</div>
      )}
    </>
  );
}

function WorkspaceShell({ children, pathname }: { children: React.ReactNode; pathname: string }) {
  const instance = useInstance();
  useSessionRenewal();
  const menuButton = useRef<HTMLButtonElement>(null);
  const searchTrigger = useRef<HTMLButtonElement>(null);
  const [searchOpen, setSearchOpen] = useState(false);

  function openSearch(button: HTMLButtonElement) {
    searchTrigger.current = button;
    setSearchOpen(true);
  }
  // abaixo de md a barra lateral vira gaveta, aberta pelo botão da barra de topo
  const [open, setOpen] = useState(false);
  const [openedAt, setOpenedAt] = useState(pathname);

  // navegar fecha a gaveta; ajuste no render em vez de efeito, como pede o React
  if (open && openedAt !== pathname) {
    setOpen(false);
  }

  useEffect(() => {
    if (!open) return;
    const sidebar = document.getElementById(SIDEBAR_ID);
    sidebar?.querySelector<HTMLElement>("[data-close-menu]")?.focus();

    const desktop = window.matchMedia?.("(min-width: 48rem)");
    const onResize = (event: MediaQueryListEvent) => {
      if (event.matches) setOpen(false);
    };

    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setOpen(false);
        menuButton.current?.focus();
      }
      if (event.key !== "Tab" || !sidebar) return;

      const focusable = Array.from(
        sidebar.querySelectorAll<HTMLElement>("a[href], button:not(:disabled)"),
      ).filter((element) => element.getClientRects().length > 0 && !element.closest("[hidden]"));
      const first = focusable[0];
      const last = focusable.at(-1);
      const focused = document.activeElement;
      const outside = !sidebar.contains(focused);
      if (event.shiftKey && (focused === first || outside)) {
        event.preventDefault();
        last?.focus();
      } else if (!event.shiftKey && (focused === last || outside)) {
        event.preventDefault();
        first?.focus();
      }
    };
    desktop?.addEventListener("change", onResize);
    window.addEventListener("keydown", onKey);
    return () => {
      desktop?.removeEventListener("change", onResize);
      window.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div className="flex min-h-full min-w-0 flex-1 flex-col [--sidebar-width:15rem]">
      <a
        href="#conteudo"
        tabIndex={open ? -1 : undefined}
        className="focus:bg-accent-solid sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-40 focus:rounded-md focus:px-4 focus:py-2 focus:text-white"
      >
        Ir para o conteúdo
      </a>
      <div className="border-border bg-card flex h-14 items-center gap-3 border-b px-4 md:hidden">
        <button
          ref={menuButton}
          type="button"
          onClick={() => {
            setOpenedAt(pathname);
            setOpen(true);
          }}
          aria-label="Abrir menu"
          aria-expanded={open}
          aria-controls={SIDEBAR_ID}
          className="text-muted-foreground hover:text-foreground focus-visible:ring-ring/50 -ml-1 flex h-9 w-9 items-center justify-center rounded focus-visible:ring-2 focus-visible:outline-none"
        >
          <Menu className="h-5 w-5" />
        </button>
        <BrandMark logo={instance.app_logo} />
        <span className="text-foreground truncate text-sm font-semibold">{instance.app_name}</span>
        <button
          type="button"
          aria-label="Buscar no painel"
          onClick={(event) => openSearch(event.currentTarget)}
          className="text-muted-foreground hover:text-foreground focus-visible:ring-ring ml-auto grid size-10 shrink-0 place-items-center rounded-md focus-visible:ring-2 focus-visible:outline-none"
        >
          <Search className="size-4" aria-hidden />
        </button>
      </div>
      {open && (
        <div
          aria-hidden
          onClick={() => {
            setOpen(false);
            menuButton.current?.focus();
          }}
          className="fixed inset-0 z-20 touch-none bg-black/50 md:hidden"
        />
      )}
      <Sidebar
        open={open}
        onSearch={openSearch}
        onClose={() => {
          setOpen(false);
          menuButton.current?.focus();
        }}
      />
      <div
        id="conteudo"
        inert={open}
        tabIndex={-1}
        className="min-w-0 flex-1 outline-none md:pl-(--sidebar-width)"
      >
        {children}
      </div>
      <SessionDialog />
      <GlobalSearch open={searchOpen} onOpenChange={setSearchOpen} trigger={searchTrigger} />
    </div>
  );
}
