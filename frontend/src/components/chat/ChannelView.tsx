import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { motion } from "motion/react";
import { Archive, ArchiveRestore, Bell, Hash, Lock, Pin, Search, Settings2, Sparkles, Users, Menu, Phone, Video } from "lucide-react";
import { toast } from "sonner";
import { apiGet, apiPatch, apiPost, apiPut, errorMessage } from "@/lib/api";
import type { ChannelOut, NotificationPreferenceIn } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { UserAvatar } from "./Avatar";
import { Composer } from "./Composer";
import { CallDialog } from "./CallDialog";
import { MessageList, TypingLine } from "./MessageList";
import { WorkspaceSettingsMenu, type MessageFilter } from "./WorkspaceSettingsMenu";
import { channelLabel, useMessages, useWorkspace } from "./hooks";

function HeaderButton({ active, onClick, label, testid, children }: { active?: boolean; onClick: () => void; label: string; testid: string; children: React.ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      data-testid={testid}
      className={cn(
        "flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-sm transition-[color,background-color,box-shadow] duration-150",
        active ? "bg-primary/15 text-primary shadow-[inset_0_0_0_1px_color-mix(in_oklab,var(--glow)_40%,transparent)]" : "text-muted-foreground hover:bg-muted hover:text-foreground",
      )}
    >
      {children}
    </button>
  );
}

function ChannelSettings({ channel, canManage }: { channel: ChannelOut; canManage: boolean }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(channel.name);
  const [topic, setTopic] = useState(channel.topic);
  const save = useMutation({
    mutationFn: () => apiPatch<ChannelOut>(`/channels/${channel.id}`, { name, topic }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["channels"] });
      setOpen(false);
      toast.success("Canal atualizado");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const toggleClosed = useMutation({
    mutationFn: () => apiPatch<ChannelOut>(`/channels/${channel.id}`, { is_closed: !channel.is_closed }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["channels"] });
      toast.success(channel.is_closed ? "Canal reaberto" : "Canal fechado");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  if (!canManage) return <p className="truncate text-xs text-muted-foreground">{channel.topic || "Sem tópico"}</p>;
  return (
    <Popover open={open} onOpenChange={(o) => { setOpen(o); if (o) { setName(channel.name); setTopic(channel.topic); } }}>
      <PopoverTrigger render={<button type="button" className="group/topic flex min-w-0 items-center gap-1 text-left text-xs text-muted-foreground transition-colors hover:text-foreground" />} data-testid="channel-settings-btn">
        <span className="truncate">{channel.topic || "Adicionar um tópico"}</span>
        <Settings2 className="size-3 shrink-0 opacity-0 transition-opacity group-hover/topic:opacity-100" />
      </PopoverTrigger>
      <PopoverContent align="start" className="w-80 space-y-3">
        <p className="text-sm font-semibold">Configurações do canal</p>
        <label className="block space-y-1 text-xs text-muted-foreground">Nome<Input value={name} maxLength={40} onChange={(e) => setName(e.target.value)} data-testid="channel-name-input" /></label>
        <label className="block space-y-1 text-xs text-muted-foreground">Tópico<Input value={topic} maxLength={200} onChange={(e) => setTopic(e.target.value)} placeholder="Sobre o que é este canal?" data-testid="channel-topic-input" /></label>
        <Button size="sm" className="w-full" onClick={() => save.mutate()} disabled={save.isPending || !name.trim()} data-testid="channel-settings-save">Salvar alterações</Button>
        <Button size="sm" variant="outline" className="w-full" onClick={() => toggleClosed.mutate()} disabled={toggleClosed.isPending} data-testid="channel-toggle-closed">
          {channel.is_closed ? <><ArchiveRestore className="size-4" /> Reabrir canal</> : <><Archive className="size-4" /> Fechar canal</>}
        </Button>
      </PopoverContent>
    </Popover>
  );
}

export function ChannelView({ channel, highlightId, onOpenNav }: { channel: ChannelOut; highlightId: string | null; onOpenNav: () => void }) {
  const { me, users, panel, openPanel, openSearch } = useWorkspace();
  const [callMode, setCallMode] = useState<"audio" | "video" | null>(null);
  const [messageFilter, setMessageFilter] = useState<MessageFilter>("all");
  const qc = useQueryClient();
  const preferences = useQuery({ queryKey: ["notification-preferences"], queryFn: () => apiGet<NotificationPreferenceIn[]>("/notifications/preferences") });
  const currentPreference = preferences.data?.find((item) => item.channel_id === channel.id)?.mode ?? "all";
  const savePreference = useMutation({
    mutationFn: (mode: NotificationPreferenceIn["mode"]) => apiPut<NotificationPreferenceIn>("/notifications/preferences", { channel_id: channel.id, mode }),
    onSuccess: (updated) => qc.setQueryData<NotificationPreferenceIn[]>(["notification-preferences"], (old = []) => [...old.filter((item) => item.channel_id !== channel.id), updated]),
    onError: (error) => toast.error(errorMessage(error, "Não foi possível salvar a preferência")),
  });
  const { data: messages = [], isLoading, isError } = useMessages(channel.id);
  const filteredMessages = useMemo(() => messages.filter((message) => {
    if (messageFilter === "mine") return message.user_id === me.user_id;
    if (messageFilter === "files") return message.files.length > 0 || !!message.gif;
    if (messageFilter === "pinned") return message.pinned;
    if (messageFilter === "mentions") return message.mentions.includes(me.user_id);
    if (messageFilter === "links") return /(?:https?:\/\/|www\.)/i.test(message.text);
    return true;
  }), [me.user_id, messageFilter, messages]);
  const [hasOlder, setHasOlder] = useState(true);
  const [loadingOlder, setLoadingOlder] = useState(false);
  useEffect(() => setHasOlder(true), [channel.id]);
  const loadOlder = useCallback(async () => {
    const oldest = messages[0]?.created_at;
    if (!oldest || loadingOlder || !hasOlder) return false;
    setLoadingOlder(true);
    try {
      const oldestId = messages[0]?.id;
      const older = await apiGet<typeof messages>(`/channels/${channel.id}/messages?before=${encodeURIComponent(oldest)}&before_id=${encodeURIComponent(oldestId ?? "")}&limit=50`);
      if (older.length < 50) setHasOlder(false);
      qc.setQueryData<typeof messages>(["messages", channel.id], (current = []) => {
        const byId = new Map([...older, ...current].map((message) => [message.id, message]));
        return [...byId.values()].sort((a, b) => a.created_at.localeCompare(b.created_at));
      });
      return older.length > 0;
    } catch (error) {
      toast.error(errorMessage(error, "Não foi possível carregar mensagens anteriores"));
      return false;
    } finally {
      setLoadingOlder(false);
    }
  }, [channel.id, hasOlder, loadingOlder, messages, qc]);
  useEffect(() => {
    const accept = (event: Event) => {
      const detail = (event as CustomEvent<{ channelId: string; video: boolean }>).detail;
      if (detail?.channelId === channel.id) setCallMode(detail.video ? "video" : "audio");
    };
    window.addEventListener("app.call.accept", accept);
    return () => window.removeEventListener("app.call.accept", accept);
  }, [channel.id]);
  const name = channelLabel(channel, me.user_id, users);
  const other = channel.is_dm ? users[channel.members.find((m) => m !== me.user_id) ?? me.user_id] : undefined;
  const lastId = messages[messages.length - 1]?.id;
  const lastRead = useRef<string | undefined>(undefined);

  // mark as read whenever the latest message in view changes
  useEffect(() => {
    if (!lastId || lastRead.current === `${channel.id}:${lastId}` || lastId.startsWith("tmp-")) return;
    lastRead.current = `${channel.id}:${lastId}`;
    apiPost(`/channels/${channel.id}/read`).then(() => qc.invalidateQueries({ queryKey: ["channels"] })).catch(() => {});
  }, [channel.id, lastId, qc]);

  const join = useMutation({
    mutationFn: () => apiPost<ChannelOut>(`/channels/${channel.id}/join`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["channels"] }),
  });

  const intro = (
    <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="px-5 pt-10 pb-6" data-testid="channel-intro">
      {channel.is_dm ? (
        <div className="flex items-end gap-4">
          <UserAvatar user={other} size="lg" presence />
          <div>
            <h2 className="type-h3-lg">{name}</h2>
            <p className="text-sm text-muted-foreground">{other?.title || "Membro do workspace"} · início da conversa direta.</p>
          </div>
        </div>
      ) : (
        <>
          <div className="mb-4 grid size-14 place-items-center rounded-2xl border border-primary/30 bg-primary/10 text-primary animate-breathe">
            {channel.is_private ? <Lock className="size-6" /> : <Hash className="size-6" />}
          </div>
          <h2 className="type-title">
            {channel.is_private ? "" : "#"}
            {name}
          </h2>
          {channel.is_closed && <span className="mt-2 inline-flex rounded-full bg-muted px-2.5 py-1 text-xs font-medium text-muted-foreground">Canal fechado</span>}
          <p className="mt-1 max-w-xl text-muted-foreground">
            Este é o início de <span className="font-medium text-foreground">#{name}</span>. {channel.topic}
          </p>
        </>
      )}
    </motion.div>
  );

  return (
    <section className="flex min-w-0 flex-1 flex-col bg-background" data-testid="channel-view">
      <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-border px-4">
        <div className="flex min-w-0 items-center gap-2">
          <button type="button" className="grid size-8 place-items-center rounded-lg text-muted-foreground hover:bg-muted md:hidden" onClick={onOpenNav} aria-label="Abrir navegação" data-testid="mobile-nav-btn">
            <Menu className="size-4" />
          </button>
          {channel.is_dm ? <UserAvatar user={other} size="sm" presence /> : channel.is_private ? <Lock className="size-4 text-primary" /> : <Hash className="size-4 text-primary" />}
          <div className="min-w-0">
            <h1 className="truncate type-bar" data-testid="channel-title">{name}</h1>
            {!channel.is_dm && <ChannelSettings channel={channel} canManage={me.is_admin} />}
            {channel.is_dm && <p className="text-xs text-muted-foreground">{other?.online ? "Online agora" : "Offline"}{other?.status_text ? ` · ${other.status_emoji} ${other.status_text}` : ""}</p>}
          </div>
        </div>
        <div className="flex items-center gap-1">
          {channel.is_closed && <span className="rounded-md bg-muted px-2 py-1 text-xs text-muted-foreground">Fechado</span>}
          {channel.is_member && (!channel.is_closed || me.is_admin) && <>
            <HeaderButton onClick={() => setCallMode("audio")} label="Iniciar chamada de áudio" testid="start-audio-call-btn"><Phone className="size-4" /></HeaderButton>
            <HeaderButton onClick={() => setCallMode("video")} label="Iniciar chamada de vídeo" testid="start-video-call-btn"><Video className="size-4" /></HeaderButton>
          </>}
          <Popover>
            <PopoverTrigger render={<button type="button" aria-label="Preferências de notificação do canal" title="Preferências de notificação" className={cn("grid size-8 place-items-center rounded-lg transition-colors", currentPreference === "muted" ? "bg-amber-400/10 text-amber-500" : "text-muted-foreground hover:bg-muted hover:text-foreground")} />} data-testid="channel-notification-settings">
              <Bell className="size-4" />
            </PopoverTrigger>
            <PopoverContent align="end" className="w-64 space-y-1">
              <p className="px-2 pb-1 text-sm font-semibold">Notificações neste canal</p>
              {([ ["all", "Todas as mensagens"], ["mentions", "Somente menções"], ["muted", "Silenciar canal"] ] as const).map(([mode, label]) => (
                <button key={mode} type="button" onClick={() => savePreference.mutate(mode)} className={cn("block w-full rounded-lg px-2 py-2 text-left text-sm", currentPreference === mode ? "bg-primary/10 text-primary" : "hover:bg-muted")}>{label}</button>
              ))}
            </PopoverContent>
          </Popover>
          {!channel.is_dm && (
            <HeaderButton onClick={() => openPanel(panel?.kind === "members" ? null : { kind: "members" })} active={panel?.kind === "members"} label="Membros" testid="members-panel-btn">
              <span className="flex -space-x-1.5">
                {channel.members.slice(0, 3).map((u) => <UserAvatar key={u} user={users[u]} size="xs" />)}
              </span>
              <span className="font-mono text-xs">{channel.members.length}</span>
              <Users className="size-4 sm:hidden" />
            </HeaderButton>
          )}
          <HeaderButton onClick={() => openPanel(panel?.kind === "pins" ? null : { kind: "pins" })} active={panel?.kind === "pins"} label="Mensagens fixadas" testid="pins-panel-btn">
            <Pin className="size-4" />
          </HeaderButton>
          <HeaderButton onClick={openSearch} label="Buscar (Ctrl+K)" testid="header-search-btn">
            <Search className="size-4" />
          </HeaderButton>
          <HeaderButton onClick={() => openPanel(panel?.kind === "ai" ? null : { kind: "ai" })} active={panel?.kind === "ai"} label="Nexus AI" testid="ai-panel-btn">
            <Sparkles className="size-4" />
            <span className="hidden text-xs font-semibold lg:inline">Nexus AI</span>
          </HeaderButton>
          <WorkspaceSettingsMenu messageFilter={messageFilter} onMessageFilterChange={setMessageFilter} />
        </div>
      </header>

      {isError ? (
        <div className="flex flex-1 items-center justify-center p-8 text-sm text-muted-foreground" data-testid="messages-error">Não foi possível carregar as mensagens. Tentando reconectar…</div>
      ) : isLoading ? (
        <div className="flex-1 space-y-4 p-6" data-testid="messages-loading">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="flex gap-3">
              <div className="animate-shimmer size-9 rounded-xl bg-[linear-gradient(90deg,var(--muted),color-mix(in_oklab,var(--glow)_12%,var(--muted)),var(--muted))]" />
              <div className="flex-1 space-y-2">
                <div className="animate-shimmer h-3 w-32 rounded bg-[linear-gradient(90deg,var(--muted),color-mix(in_oklab,var(--glow)_12%,var(--muted)),var(--muted))]" />
                <div className="animate-shimmer h-3 w-2/3 rounded bg-[linear-gradient(90deg,var(--muted),color-mix(in_oklab,var(--glow)_12%,var(--muted)),var(--muted))]" />
              </div>
            </div>
          ))}
        </div>
      ) : (
        <MessageList messages={filteredMessages} channelId={channel.id} highlightId={highlightId} header={intro} onLoadOlder={loadOlder} hasOlder={hasOlder} loadingOlder={loadingOlder} emptyMessage={messages.length > 0 ? "Nenhuma mensagem corresponde a este filtro." : undefined} />
      )}

      <TypingLine channelId={channel.id} />
      {channel.is_closed && !me.is_admin ? (
        <div className="m-4 rounded-2xl border border-border bg-muted/50 p-4 text-sm text-muted-foreground" data-testid="channel-closed-notice">Este canal está fechado. Você pode consultar o histórico, mas não enviar novas mensagens.</div>
      ) : channel.is_member || me.is_admin ? (
        <Composer channelId={channel.id} placeholder={channel.is_dm ? `Mensagem para ${name}` : `Mensagem em #${name}`} testid="message-composer" />
      ) : channel.is_closed ? (
        <div className="m-4 rounded-2xl border border-border bg-muted/50 p-4 text-sm text-muted-foreground">Este canal está fechado para novas interações.</div>
      ) : (
        <div className="m-4 flex items-center justify-between rounded-2xl border border-border bg-card p-4">
          <p className="text-sm text-muted-foreground">Você está visualizando <span className="font-semibold text-foreground">#{name}</span>.</p>
          <Button onClick={() => join.mutate()} disabled={join.isPending} data-testid="join-channel-btn">Entrar no canal</Button>
        </div>
      )}
      {callMode && <CallDialog channel={channel} video={callMode === "video"} open onOpenChange={(open) => { if (!open) setCallMode(null); }} />}
    </section>
  );
}
