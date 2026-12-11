import { useEffect, useState } from "react";
import { useTheme } from "next-themes";
import { Bell, BellOff, Check, Moon, Settings2, Sun, UserRound } from "lucide-react";
import { toast } from "sonner";
import { useWorkspace } from "./hooks";
import { SettingsDialog } from "./SettingsDialog";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { disablePushNotifications, enablePushNotifications, getPushSubscription } from "@/lib/push";
import { cn } from "@/lib/utils";

export type MessageFilter = "all" | "mine" | "files" | "pinned" | "mentions" | "links";

const FILTERS: { id: MessageFilter; label: string; description: string }[] = [
  { id: "all", label: "Todas", description: "Mostrar todas as mensagens" },
  { id: "mine", label: "Minhas mensagens", description: "Enviadas por você" },
  { id: "files", label: "Com arquivos", description: "Anexos e GIFs" },
  { id: "pinned", label: "Fixadas", description: "Mensagens fixadas no canal" },
  { id: "mentions", label: "Menções a mim", description: "Mensagens que mencionam você" },
  { id: "links", label: "Com links", description: "Mensagens com endereços da web" },
];

export function WorkspaceSettingsMenu({ messageFilter, onMessageFilterChange }: { messageFilter?: MessageFilter; onMessageFilterChange?: (filter: MessageFilter) => void }) {
  const { me } = useWorkspace();
  const { resolvedTheme, setTheme } = useTheme();
  const [open, setOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [pushEnabled, setPushEnabled] = useState(false);
  const pushSupported = typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window;

  useEffect(() => {
    if (pushSupported) void getPushSubscription().then((subscription) => setPushEnabled(!!subscription)).catch(() => setPushEnabled(false));
  }, [pushSupported]);

  const togglePush = async () => {
    try {
      if (pushEnabled) {
        await disablePushNotifications();
        setPushEnabled(false);
        toast.success("Notificações em segundo plano desativadas");
      } else {
        await enablePushNotifications();
        setPushEnabled(true);
        toast.success("Notificações em segundo plano ativadas");
      }
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Não foi possível atualizar as notificações.");
    }
  };

  const activeFilter = FILTERS.find((filter) => filter.id === messageFilter);
  return <>
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger render={<button type="button" aria-label="Configurações" title="Configurações" className={cn("relative grid size-8 shrink-0 place-items-center rounded-lg text-muted-foreground transition-colors hover:bg-muted hover:text-foreground", (profileOpen || (messageFilter && messageFilter !== "all")) && "text-primary")} />} data-testid="workspace-settings-btn">
        <Settings2 className="size-4" />
        {messageFilter && messageFilter !== "all" && <span className="absolute right-1 top-1 size-1.5 rounded-full bg-primary" />}
      </PopoverTrigger>
      <PopoverContent align="end" className="max-h-[min(80vh,620px)] w-[min(360px,calc(100vw-1.5rem))] overflow-y-auto p-3">
        <div className="border-b border-border px-1 pb-3">
          <p className="text-sm font-semibold">Configurações</p>
          <p className="mt-0.5 truncate text-xs text-muted-foreground">{me.name_emoji && `${me.name_emoji} `}{me.name}</p>
        </div>

        <section className="space-y-1 border-b border-border py-3">
          <p className="px-1 pb-1 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Perfil e aparência</p>
          <button type="button" onClick={() => { setOpen(false); setProfileOpen(true); }} className="flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left text-sm transition-colors hover:bg-muted" data-testid="settings-profile-btn">
            <UserRound className="size-4 text-primary" /> <span className="flex-1">Nome, emoji e tipografia</span>
          </button>
          <button type="button" onClick={() => setTheme(resolvedTheme === "light" ? "dark" : "light")} className="flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left text-sm transition-colors hover:bg-muted" data-testid="settings-theme-btn">
            {resolvedTheme === "light" ? <Moon className="size-4 text-primary" /> : <Sun className="size-4 text-primary" />}
            <span className="flex-1">Tema {resolvedTheme === "light" ? "escuro" : "claro"}</span>
          </button>
          {pushSupported && <button type="button" onClick={() => void togglePush()} className="flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left text-sm transition-colors hover:bg-muted" data-testid="settings-push-btn">
            {pushEnabled ? <BellOff className="size-4 text-primary" /> : <Bell className="size-4 text-primary" />}
            <span className="flex-1">Notificações em segundo plano</span>
            <span className="text-xs text-muted-foreground">{pushEnabled ? "Ativas" : "Desativadas"}</span>
          </button>}
        </section>

        {messageFilter && onMessageFilterChange && <section className="space-y-1 pt-3" data-testid="message-filter-options">
          <div className="px-1 pb-1">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Filtrar mensagens</p>
            <p className="mt-1 text-xs text-muted-foreground">{activeFilter?.description ?? "Filtra as mensagens já carregadas neste canal."}</p>
          </div>
          {FILTERS.map((filter) => <button key={filter.id} type="button" onClick={() => onMessageFilterChange(filter.id)} aria-pressed={messageFilter === filter.id} className={cn("flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left text-sm transition-colors", messageFilter === filter.id ? "bg-primary/10 text-primary" : "hover:bg-muted")} data-testid={`message-filter-${filter.id}`}>
            <span className="flex-1">{filter.label}</span>{messageFilter === filter.id && <Check className="size-4" />}
          </button>)}
          {messageFilter !== "all" && <button type="button" onClick={() => onMessageFilterChange("all")} className="mt-1 w-full rounded-lg px-2 py-2 text-left text-xs text-muted-foreground hover:bg-muted hover:text-foreground" data-testid="message-filter-clear">Limpar filtro</button>}
        </section>}
      </PopoverContent>
    </Popover>
    <SettingsDialog open={profileOpen} onOpenChange={setProfileOpen} me={me} />
  </>;
}
