"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Badge } from "@/components/ui/status-badge";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import type { components } from "@/lib/api/schema.d.ts";
import { ROLE_HINTS, ROLE_LABELS, ROLES, type UserRole } from "@/lib/api/users";
import { formatDateTime } from "@/lib/format";

type CreatedInvite = components["schemas"]["InviteLinkResponse"];
type InviteLink = { email: string; url: string };

const INVITES_KEY = ["user-invites"];
const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground placeholder:text-muted-foreground transition-colors focus:border-accent focus:outline-none";

/** Convites por link: criar, reenviar e cancelar (ADR-0058). */
export function UserInvites({ creating, onDone }: { creating: boolean; onDone: () => void }) {
  const queryClient = useQueryClient();
  // o link só existe na resposta da criação e do reenvio; sair da tela o perde
  const [link, setLink] = useState<InviteLink | null>(null);
  const { data: invites } = useQuery({
    queryKey: INVITES_KEY,
    queryFn: async () => {
      const result = await client.GET("/api/v1/users/invites");
      if (!result.data) throw new Error("Falha ao carregar convites");
      return result.data;
    },
  });
  const refresh = () => void queryClient.invalidateQueries({ queryKey: INVITES_KEY });

  function onIssued(invite: CreatedInvite) {
    // sem PUBLIC_URL na API o link vem relativo: completa com o endereço em uso
    setLink(
      invite.link
        ? { email: invite.email, url: new URL(invite.link, window.location.origin).toString() }
        : null,
    );
    if (invite.email_sent) toast.success(`Convite enviado para ${invite.email}`);
    refresh();
  }

  const resend = useMutation({
    mutationFn: async (inviteId: string) => {
      const result = await client.POST("/api/v1/users/invites/{invite_id}/resend", {
        params: { path: { invite_id: inviteId } },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao reenviar"));
      return result.data!;
    },
    onSuccess: onIssued,
    onError: (error) => toast.error(error.message),
  });
  const cancel = useMutation({
    mutationFn: async (inviteId: string) => {
      const result = await client.DELETE("/api/v1/users/invites/{invite_id}", {
        params: { path: { invite_id: inviteId } },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao cancelar"));
    },
    onSuccess: () => {
      setLink(null);
      toast.success("Convite cancelado");
    },
    onError: (error) => toast.error(error.message),
    onSettled: refresh,
  });
  const busy = resend.isPending || cancel.isPending;

  return (
    <>
      {creating && (
        <InviteForm
          onCancel={onDone}
          onCreated={(invite) => {
            onIssued(invite);
            onDone();
          }}
        />
      )}
      {link && <InviteLinkBox link={link} onClose={() => setLink(null)} />}
      {invites && invites.length > 0 && (
        <section aria-label="Convites pendentes" className="flex flex-col gap-2">
          <h2 className="text-foreground text-[13px] font-medium">Convites pendentes</h2>
          <ul className="border-border bg-card rounded border px-4">
            {invites.map((invite) => (
              <li
                key={invite.id}
                className="border-border flex flex-wrap items-center justify-between gap-2 border-b py-2.5 last:border-b-0"
              >
                <div className="flex min-w-0 flex-col gap-0.5">
                  <span className="text-foreground flex flex-wrap items-center gap-2 text-[13px]">
                    <span className="break-all">{invite.email}</span>
                    <Badge tone={invite.expired ? "neutral" : "pending"}>
                      {invite.expired ? "Vencido" : "Pendente"}
                    </Badge>
                  </span>
                  <span className="text-muted-foreground text-[11px]">
                    {ROLE_LABELS[invite.role]}, {invite.expired ? "venceu" : "vale até"}{" "}
                    {formatDateTime(invite.expires_at)}
                  </span>
                </div>
                <div className="flex gap-2">
                  <Button
                    size="xs"
                    variant="muted"
                    disabled={busy}
                    onClick={() => resend.mutate(invite.id)}
                  >
                    Reenviar
                  </Button>
                  <Button
                    size="xs"
                    variant="subtleDestructive"
                    disabled={busy}
                    onClick={() => cancel.mutate(invite.id)}
                  >
                    Cancelar convite
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

function InviteForm({
  onCancel,
  onCreated,
}: {
  onCancel: () => void;
  onCreated: (invite: CreatedInvite) => void;
}) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<UserRole>("editor");
  const create = useMutation({
    mutationFn: async () => {
      const result = await client.POST("/api/v1/users/invites", { body: { email, role } });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao convidar"));
      return result.data!;
    },
    onSuccess: onCreated,
  });

  return (
    <form
      aria-label="Convidar usuário"
      className="border-border bg-card flex flex-col gap-4 rounded border p-4"
      onSubmit={(event) => {
        event.preventDefault();
        create.mutate();
      }}
    >
      <FieldGroup>
        <Field>
          <FieldLabel htmlFor="invite-email">E-mail</FieldLabel>
          <input
            id="invite-email"
            type="email"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            placeholder="pessoa@empresa.com"
            className={inputCls}
          />
          <FieldDescription>
            A pessoa recebe um link de uso único, válido por 72 horas, e escolhe a própria senha.
          </FieldDescription>
        </Field>
        <Field>
          <FieldLabel htmlFor="invite-role">Papel</FieldLabel>
          <select
            id="invite-role"
            value={role}
            onChange={(event) => setRole(event.target.value as UserRole)}
            className={inputCls}
          >
            {ROLES.map((roleOption) => (
              <option key={roleOption} value={roleOption}>
                {ROLE_LABELS[roleOption]}
              </option>
            ))}
          </select>
          <FieldDescription>{ROLE_HINTS[role]}</FieldDescription>
        </Field>
      </FieldGroup>
      {create.isError && (
        <p className="text-destructive text-[13px]" role="alert">
          {create.error.message}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <Button variant="muted" onClick={onCancel}>
          Cancelar
        </Button>
        <Button type="submit" variant="strong" disabled={create.isPending}>
          {create.isPending ? "Criando…" : "Criar convite"}
        </Button>
      </div>
    </form>
  );
}

function InviteLinkBox({ link, onClose }: { link: InviteLink; onClose: () => void }) {
  async function copy() {
    try {
      await navigator.clipboard.writeText(link.url);
      toast.success("Link copiado");
    } catch {
      toast.error("Não foi possível copiar: selecione o link");
    }
  }

  return (
    <div className="border-border bg-card flex flex-col gap-2 rounded border p-4">
      <label htmlFor="invite-link" className="text-foreground text-[13px] font-medium">
        Link do convite
      </label>
      <p className="text-muted-foreground text-[13px]">
        O e-mail não foi enviado. Repasse o link a {link.email} por um canal seguro: quem o abrir
        cria a conta. Ele não aparece de novo.
      </p>
      <div className="flex flex-wrap gap-2">
        <input
          id="invite-link"
          readOnly
          value={link.url}
          onFocus={(event) => event.target.select()}
          className={`${inputCls} min-w-0 flex-1 font-mono`}
        />
        <Button size="sm" variant="strong" onClick={() => void copy()}>
          Copiar
        </Button>
        <Button size="sm" variant="muted" onClick={onClose}>
          Fechar
        </Button>
      </div>
    </div>
  );
}
