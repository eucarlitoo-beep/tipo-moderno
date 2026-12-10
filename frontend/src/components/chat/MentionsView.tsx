import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AtSign, Bell, Check, Hash, MessageCircle, Ticket } from "lucide-react";
import { toast } from "sonner";
import { apiGet, apiPatch, apiPost } from "@/lib/api";
import type { ActivityOut } from "@/lib/types";
import { fullDate } from "@/lib/format";
import { ViewShell } from "@/components/views/ViewShell";
import { useWorkspace } from "./hooks";
import { UserAvatar } from "./Avatar";

const FILTERS = [
  ["all", "Tudo"], ["unread", "Não lidas"], ["mentions", "Menções"],
  ["dms", "Mensagens diretas"], ["replies", "Respostas"], ["tickets", "Chamados"],
] as const;
const EVENT_ICONS = { ticket: Ticket, mention: AtSign, dm: MessageCircle, reply: MessageCircle, reminder: Bell, github: Bell };

export function MentionsView({ onOpenNav }: { onOpenNav: () => void }) {
  const { me, users, channels, goToChannel } = useWorkspace();
  const [filter, setFilter] = useState<(typeof FILTERS)[number][0]>("all");
  const qc = useQueryClient();
  const queryKey = ["activity", filter];
  const { data = [], isLoading, isError } = useQuery({
    queryKey,
    queryFn: () => apiGet<ActivityOut[]>(`/activity?filter=${filter}`),
    refetchInterval: 30_000,
  });
  const markRead = useMutation({
    mutationFn: (id: string) => apiPatch<void>(`/activity/${id}`, {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["activity"] }),
  });
  const markAllRead = useMutation({
    mutationFn: () => apiPost<void>("/activity/read"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["activity"] }),
  });
  const channelById = Object.fromEntries(channels.map((c) => [c.id, c]));
  const open = (item: ActivityOut) => {
    if (!item.read) markRead.mutate(item.id);
    if (item.ticket_id) goToChannel("tickets");
    else if (item.channel_id) goToChannel(item.channel_id, item.message_id ?? undefined);
  };

  return (
    <ViewShell icon={AtSign} title="Atividade" subtitle={`Notificações do workspace · @${me.handle}`} actions={(
      <button type="button" onClick={() => markAllRead.mutate()} disabled={markAllRead.isPending || !data.some((x) => !x.read)} className="rounded-lg px-2.5 py-1.5 text-xs font-medium text-primary hover:bg-primary/10 disabled:opacity-50">
        <Check className="mr-1 inline size-3.5" />Marcar tudo como lido
      </button>
    )} onOpenNav={onOpenNav} testid="activity-view">
      <div className="sticky top-0 z-10 border-b border-border bg-background/90 px-4 py-2 backdrop-blur sm:px-6">
        <div className="mx-auto flex max-w-3xl gap-1 overflow-x-auto">
          {FILTERS.map(([id, label]) => <button key={id} type="button" onClick={() => setFilter(id)} className={`shrink-0 rounded-full px-3 py-1.5 text-xs font-medium ${filter === id ? "bg-primary/15 text-primary" : "text-muted-foreground hover:bg-muted"}`}>{label}</button>)}
        </div>
      </div>
      <div className="mx-auto max-w-3xl space-y-2 p-4 sm:p-6">
        {isLoading && <p className="py-10 text-center text-sm text-muted-foreground">Carregando atividade…</p>}
        {isError && <p className="py-10 text-center text-sm text-destructive">Não foi possível carregar as notificações.</p>}
        {!isLoading && !isError && data.length === 0 && (
          <div className="py-16 text-center" data-testid="mentions-empty">
            <Bell className="mx-auto mb-3 size-10 text-primary/50" />
            <h2 className="type-h3">Tudo em dia</h2>
            <p className="mt-1 text-sm text-muted-foreground">Menções, mensagens e atualizações de chamados aparecerão aqui.</p>
          </div>
        )}
        {data.map((item) => {
          const EventIcon = EVENT_ICONS[item.kind];
          const channel = item.channel_id ? channelById[item.channel_id] : undefined;
          return (
            <div key={item.id} className={`flex gap-3 rounded-2xl border p-3 transition-colors ${item.read ? "border-border bg-card/50" : "border-primary/30 bg-primary/[0.04]"}`}>
              <UserAvatar user={users[item.actor_id]} size="sm" />
              <button type="button" onClick={() => open(item)} className="min-w-0 flex-1 text-left">
                <p className="flex flex-wrap items-center gap-1.5 text-sm font-semibold">
                  <EventIcon className="size-3.5 text-primary" />{item.title}
                  {channel && <span className="flex items-center gap-0.5 text-xs font-normal text-muted-foreground"><Hash className="size-3" />{channel.name}</span>}
                  <span className="ml-auto text-[10px] font-normal text-muted-foreground">{fullDate(item.created_at)}</span>
                </p>
                {item.body && <p className="mt-1 line-clamp-2 text-sm text-muted-foreground">{item.body}</p>}
              </button>
              {!item.read && <button type="button" aria-label="Marcar como lida" title="Marcar como lida" onClick={() => markRead.mutate(item.id)} className="self-center rounded-lg p-2 text-primary hover:bg-primary/10"><Check className="size-4" /></button>}
            </div>
          );
        })}
      </div>
    </ViewShell>
  );
}
