import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, Save } from "lucide-react";
import { toast } from "sonner";
import { apiGet, apiPut, errorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { useWorkspace } from "@/components/chat/hooks";
import { ViewShell } from "./ViewShell";

type CanvasDoc = { channel_id: string; content: string; updated_at: string | null; updated_by: string | null };

export function CanvasView({ onOpenNav }: { onOpenNav: () => void }) {
  const { channels } = useWorkspace();
  const available = channels.filter((channel) => !channel.is_dm && channel.is_member);
  const [channelId, setChannelId] = useState(available.find((channel) => channel.name === "geral")?.id ?? available[0]?.id ?? "");
  const [content, setContent] = useState("");
  const qc = useQueryClient();
  const canvas = useQuery({ queryKey: ["canvas", channelId], queryFn: () => apiGet<CanvasDoc>(`/channels/${channelId}/canvas`), enabled: !!channelId });
  useEffect(() => setContent(canvas.data?.content ?? ""), [channelId, canvas.data?.updated_at]);
  const save = useMutation({
    mutationFn: () => apiPut<CanvasDoc>(`/channels/${channelId}/canvas`, { content }),
    onSuccess: (doc) => { qc.setQueryData(["canvas", channelId], doc); toast.success("Canvas salvo para o canal"); },
    onError: (error) => toast.error(errorMessage(error, "Não foi possível salvar o canvas")),
  });

  return <ViewShell icon={FileText} title="Canvas compartilhado" subtitle="Notas e informações do canal" onOpenNav={onOpenNav} testid="canvas-view" actions={<Button size="sm" onClick={() => save.mutate()} disabled={!channelId || save.isPending || canvas.isPending}><Save className="size-4" /> Salvar</Button>}>
    <div className="mx-auto flex h-full w-full max-w-5xl flex-col gap-3 p-4 sm:p-6">
      <label htmlFor="canvas-channel" className="text-xs font-medium text-muted-foreground">Canal</label>
      <select id="canvas-channel" value={channelId} onChange={(event) => setChannelId(event.target.value)} className="h-10 w-full rounded-lg border border-border bg-background px-3 text-sm">
        {available.map((channel) => <option key={channel.id} value={channel.id}>#{channel.name}</option>)}
      </select>
      {canvas.isError ? <p className="text-sm text-destructive">Não foi possível carregar o canvas.</p> : <Textarea value={content} onChange={(event) => setContent(event.target.value)} maxLength={50000} placeholder="Registre decisões, links, pautas e informações importantes deste canal…" className="min-h-[50vh] flex-1 resize-y font-mono text-sm leading-relaxed" aria-label="Conteúdo compartilhado do canal" />}
      <p className="text-xs text-muted-foreground">Todos os membros com acesso ao canal podem consultar e editar este conteúdo. Limite: 50 mil caracteres.</p>
    </div>
  </ViewShell>;
}
