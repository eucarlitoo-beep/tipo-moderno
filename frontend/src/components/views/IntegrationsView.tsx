import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, Check, ExternalLink, Github, HardDrive, Link2, Unplug } from "lucide-react";
import { toast } from "sonner";
import { apiDelete, apiGet } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { ViewShell, relTime } from "./ViewShell";

type Status = { google: { configured: boolean; connected: boolean; email: string }; github?: { configured: boolean; channel: string } };
type DriveFile = { id: string; name: string; mimeType: string; webViewLink?: string; modifiedTime?: string };
type CalendarEvent = { id: string; summary?: string; htmlLink?: string; start?: { dateTime?: string; date?: string }; end?: { dateTime?: string; date?: string } };
const eventTime = (value?: string) => value ? new Date(value).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: value.includes("T") ? "short" : undefined }) : "";

export function IntegrationsView({ onOpenNav }: { onOpenNav: () => void }) {
  const qc = useQueryClient();
  const [tab, setTab] = useState<"files" | "events">("events");
  const status = useQuery({ queryKey: ["integration-status"], queryFn: () => apiGet<Status>("/integrations") });
  const files = useQuery({ queryKey: ["google-files"], queryFn: () => apiGet<DriveFile[]>("/integrations/google/files"), enabled: !!status.data?.google.connected });
  const events = useQuery({ queryKey: ["google-events"], queryFn: () => apiGet<CalendarEvent[]>("/integrations/google/events"), enabled: !!status.data?.google.connected });
  const disconnect = useMutation({ mutationFn: () => apiDelete("/integrations/google"), onSuccess: async () => { await qc.invalidateQueries({ queryKey: ["integration-status"] }); toast.success("Conta Google desconectada"); } });
  const startConnect = () => { window.location.href = "/api/integrations/google/authorize"; };
  const g = status.data?.google;

  return <ViewShell icon={Link2} title="Integrações" subtitle="Conecte serviços externos ao workspace" onOpenNav={onOpenNav} testid="integrations-view">
    <div className="mx-auto grid w-full max-w-4xl gap-4 p-4 md:grid-cols-2">
      <section className="rounded-2xl border border-border bg-card p-5">
        <div className="flex items-center gap-3"><span className="grid size-10 place-items-center rounded-xl bg-primary/10 text-primary"><HardDrive className="size-5" /></span><div><h2 className="font-semibold">Google Drive e Agenda</h2><p className="text-xs text-muted-foreground">Arquivos recentes e próximos eventos</p></div></div>
        <div className="mt-4 flex items-center gap-2 text-sm">{g?.connected ? <><Check className="size-4 text-emerald-500" /> Conectado{g.email ? ` como ${g.email}` : ""}</> : <><span className="size-2 rounded-full bg-muted-foreground" /> {g?.configured ? "Não conectado" : "Aguardando configuração do servidor"}</>}</div>
        <div className="mt-4 flex gap-2">{g?.connected ? <Button variant="outline" onClick={() => { setTab("events"); void events.refetch(); }}><CalendarDays className="size-4" /> Atualizar agenda</Button> : <Button onClick={startConnect} disabled={!g?.configured}><Link2 className="size-4" /> Conectar Google</Button>}{g?.connected && <Button variant="ghost" onClick={() => disconnect.mutate()} disabled={disconnect.isPending}><Unplug className="size-4" /> Desconectar</Button>}</div>
        {!g?.configured && <p className="mt-3 text-xs leading-relaxed text-muted-foreground">O administrador deve configurar GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REDIRECT_URI, GOOGLE_TOKEN_ENCRYPTION_KEY e FRONTEND_URL no ambiente do backend e cadastrar a URL de callback no Google Cloud.</p>}
      </section>
      {status.data?.github && <section className="rounded-2xl border border-border bg-card p-5">
        <div className="flex items-center gap-3"><span className="grid size-10 place-items-center rounded-xl bg-primary/10 text-primary"><Github className="size-5" /></span><div><h2 className="font-semibold">GitHub</h2><p className="text-xs text-muted-foreground">Avisos de pull requests no canal #{status.data.github.channel}</p></div></div>
        <p className="mt-4 flex items-center gap-2 text-sm">{status.data.github.configured ? <><Check className="size-4 text-emerald-500" /> Webhook configurado</> : "Webhook aguardando configuração"}</p>
        <p className="mt-3 break-all rounded-lg bg-muted p-2 font-mono text-xs">{window.location.origin}/api/integrations/github/webhook</p>
        <p className="mt-2 text-xs text-muted-foreground">No GitHub, cadastre essa URL como webhook, selecione Pull requests e defina o mesmo segredo de GITHUB_WEBHOOK_SECRET no backend.</p>
      </section>}
      <section className="rounded-2xl border border-dashed border-border bg-card/50 p-5" data-testid="future-integrations">
        <div className="flex items-center gap-3"><span className="grid size-10 place-items-center rounded-xl bg-muted text-muted-foreground"><Link2 className="size-5" /></span><div><h2 className="font-semibold">Outros conectores</h2><p className="text-xs text-muted-foreground">Microsoft 365, OneDrive e novos serviços</p></div></div>
        <p className="mt-4 text-sm text-muted-foreground">Ainda não disponíveis. Cada conexão será ativada somente após implementar a API oficial, as permissões necessárias e o armazenamento seguro das credenciais.</p>
      </section>
      {g?.connected && <section className="rounded-2xl border border-border bg-card p-5 md:col-span-2">
        <div className="mb-4 flex gap-2"><Button size="sm" variant={tab === "events" ? "default" : "outline"} onClick={() => setTab("events")}><CalendarDays className="size-4" /> Próximos eventos</Button><Button size="sm" variant={tab === "files" ? "default" : "outline"} onClick={() => setTab("files")}><HardDrive className="size-4" /> Arquivos recentes</Button></div>
        {tab === "events" ? <div className="divide-y divide-border">{events.data?.map((event) => { const when = event.start?.dateTime ?? event.start?.date; return <a key={event.id} href={event.htmlLink} target="_blank" rel="noreferrer" className="flex items-center justify-between gap-3 py-3 hover:text-primary"><span className="truncate text-sm">{event.summary || "Evento sem título"}</span><span className="shrink-0 text-xs text-muted-foreground">{eventTime(when)} <ExternalLink className="inline size-3" /></span></a>; })}{events.data?.length === 0 && <p className="py-5 text-sm text-muted-foreground">Nenhum evento próximo.</p>}</div> : <div className="divide-y divide-border">{files.data?.map((file) => <a key={file.id} href={file.webViewLink} target="_blank" rel="noreferrer" className="flex items-center justify-between gap-3 py-3 hover:text-primary"><span className="truncate text-sm">{file.name}</span><span className="shrink-0 text-xs text-muted-foreground">{file.modifiedTime ? relTime(file.modifiedTime) : ""} <ExternalLink className="inline size-3" /></span></a>)}{files.data?.length === 0 && <p className="py-5 text-sm text-muted-foreground">Nenhum arquivo encontrado.</p>}</div>}
      </section>}
    </div>
  </ViewShell>;
}
