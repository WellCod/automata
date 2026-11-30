"use client";

import { Menu } from "lucide-react";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useInstance } from "@/lib/instance";
import { BrandMark, Sidebar, SIDEBAR_ID } from "./sidebar";

const BARE_PAGES = ["/login", "/trocar-senha", "/esqueci-senha", "/redefinir-senha"];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  // login, senha provisória e recuperação abrem sem a barra lateral
  const withSidebar = !BARE_PAGES.includes(pathname);
  if (!withSidebar) return <div className="min-h-full flex-1">{children}</div>;

  return <WorkspaceShell pathname={pathname}>{children}</WorkspaceShell>;
}

function WorkspaceShell({ children, pathname }: { children: React.ReactNode; pathname: string }) {
  const instance = useInstance();
  const menuButton = useRef<HTMLButtonElement>(null);
  // abaixo de md a barra lateral vira gaveta, aberta pelo botão da barra de topo
  const [open, setOpen] = useState(false);
  const [openedAt, setOpenedAt] = useState(pathname);

  // navegar fecha a gaveta; ajuste no render em vez de efeito, como pede o React
  if (open && openedAt !== pathname) {
    setOpen(false);
  }

  useEffect(() => {
    if (!open) return;
    document.getElementById(SIDEBAR_ID)?.querySelector<HTMLElement>("[data-close-menu]")?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        menuButton.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <div className="flex min-h-full min-w-0 flex-1 flex-col [--sidebar-width:14rem]">
      <a
        href="#conteudo"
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
      </div>
      {open && (
        <div
          aria-hidden
          onClick={() => {
            setOpen(false);
            menuButton.current?.focus();
          }}
          className="fixed inset-0 z-20 bg-black/40 md:hidden"
        />
      )}
      <Sidebar
        open={open}
        onClose={() => {
          setOpen(false);
          menuButton.current?.focus();
        }}
      />
      <div
        id="conteudo"
        tabIndex={-1}
        className="min-w-0 flex-1 outline-none md:pl-(--sidebar-width)"
      >
        {children}
      </div>
    </div>
  );
}
