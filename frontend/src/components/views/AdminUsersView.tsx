import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Shield, UserRoundCheck, UserRoundX } from "lucide-react";
import { toast } from "sonner";
import { apiGet, apiPatch, errorMessage } from "@/lib/api";
import type { AdminUserOut } from "@/lib/types";
import { useWorkspace } from "@/components/chat/hooks";
import { Button } from "@/components/ui/button";
import { ViewShell } from "./ViewShell";

type AuditEvent = { actor_id: string; target_id: string; action: "disabled" | "enabled"; created_at: string };

export function AdminUsersView({ onOpenNav }: { onOpenNav: () => void }) {
  const { me } = useWorkspace();
  const qc = useQueryClient();
  const users = useQuery({ queryKey: ["admin-users"], queryFn: () => apiGet<AdminUserOut[]>("/admin/users"), enabled: me.is_admin });
  const audit = useQuery({ queryKey: ["admin-audit"], queryFn: () => apiGet<AuditEvent[]>("/admin/audit?limit=100"), enabled: me.is_admin });
  const update = useMutation({
    mutationFn: ({ userId, disabled }: { userId: string; disabled: boolean }) => apiPatch<AdminUserOut>(`/admin/users/${encodeURIComponent(userId)}`, { disabled }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin-users"] }); qc.invalidateQueries({ queryKey: ["admin-audit"] }); toast.success("Acesso atualizado"); },
    onError: (error) => toast.error(errorMessage(error)),
  });
  const names = new Map((users.data ?? []).map((user) => [user.user_id, user.name]));

  return <ViewShell icon={Shield} title="Administração de usuários" subtitle="Acesso ao workspace e registro de alterações" onOpenNav={onOpenNav} testid="admin-users-view">
    <div className="mx-auto max-w-5xl space-y-8 p-4 sm:p-6">
      <section className="space-y-3">
        <div><h2 className="type-h3">Membros</h2><p className="text-sm text-muted-foreground">Administradores são definidos por ADMIN_USER_IDS no servidor e não podem ser rebaixados aqui.</p></div>
        {users.isPending ? <p className="text-sm text-muted-foreground">Carregando membros…</p> : users.isError ? <p className="text-sm text-destructive">Não foi possível carregar a lista de usuários.</p> : <ul className="divide-y divide-border rounded-2xl border border-border">
          {(users.data ?? []).map((user) => <li key={user.user_id} className="flex flex-wrap items-center gap-3 p-3 sm:p-4">
            <div className="min-w-0 flex-1"><p className="truncate font-semibold">{user.name}</p><p className="truncate text-xs text-muted-foreground">@{user.handle} · {user.email || "sem e-mail"}</p></div>
            <span className={`rounded-full px-2.5 py-1 text-xs ${user.is_admin ? "bg-primary/10 text-primary" : "bg-muted text-muted-foreground"}`}>{user.is_admin ? "Administrador" : "Membro"}</span>
            {user.disabled && <span className="rounded-full bg-destructive/10 px-2.5 py-1 text-xs text-destructive">Suspenso</span>}
            {!user.is_admin && <Button variant={user.disabled ? "outline" : "destructive"} size="sm" onClick={() => update.mutate({ userId: user.user_id, disabled: !user.disabled })} disabled={update.isPending} aria-label={`${user.disabled ? "Restaurar" : "Suspender"} acesso de ${user.name}`}>
              {user.disabled ? <><UserRoundCheck className="size-4" /> Restaurar</> : <><UserRoundX className="size-4" /> Suspender</>}
            </Button>}
          </li>)}
        </ul>}
      </section>
      <section className="space-y-3">
        <div><h2 className="type-h3">Auditoria</h2><p className="text-sm text-muted-foreground">Ações recentes de suspensão e restauração.</p></div>
        {audit.data?.length ? <ol className="space-y-2">{audit.data.map((entry, index) => <li key={`${entry.created_at}-${index}`} className="rounded-xl border border-border bg-card/50 p-3 text-sm"><span className="font-semibold">{names.get(entry.actor_id) ?? entry.actor_id}</span> {entry.action === "disabled" ? "suspendeu" : "restaurou"} <span className="font-semibold">{names.get(entry.target_id) ?? entry.target_id}</span><time className="ml-2 text-xs text-muted-foreground">{new Date(entry.created_at).toLocaleString("pt-BR")}</time></li>)}</ol> : <p className="text-sm text-muted-foreground">Nenhuma ação registrada.</p>}
      </section>
    </div>
  </ViewShell>;
}
