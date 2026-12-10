import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bookmark, CalendarClock, Check, Circle, ListTodo, MessageSquareText, Trash2 } from "lucide-react";
import { apiDelete, apiGet, apiPatch } from "@/lib/api";
import type { SavedItemOut } from "@/lib/types";
import { ViewShell } from "./ViewShell";

export function SavedView({ onOpenNav, initialKind = "saved" }: { onOpenNav: () => void; initialKind?: "saved" | "task" }) {
  const [kind, setKind] = useState<"saved" | "task">(initialKind);
  const queryClient = useQueryClient();
  const queryKey = ["saved", kind];
  const { data = [], isLoading } = useQuery({ queryKey, queryFn: () => apiGet<SavedItemOut[]>(`/saved?kind=${kind}`) });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["saved"] });
  const update = useMutation({ mutationFn: ({ id, body }: { id: string; body: Record<string, unknown> }) => apiPatch<SavedItemOut>(`/saved/${id}`, body), onSuccess: refresh });
  const remove = useMutation({ mutationFn: (id: string) => apiDelete(`/saved/${id}`), onSuccess: refresh });
  const title = kind === "saved" ? "Itens salvos" : "Tarefas";

  return (
    <ViewShell icon={kind === "saved" ? Bookmark : ListTodo} title={title} subtitle="Mensagens e arquivos para consultar depois" onOpenNav={onOpenNav} testid="saved-view">
      <div className="mx-auto max-w-3xl p-4 sm:p-6">
        <div className="mb-4 flex gap-2 border-b border-border">
          {(["saved", "task"] as const).map((id) => <button key={id} type="button" onClick={() => setKind(id)} className={`border-b-2 px-3 py-2 text-sm font-medium ${kind === id ? "border-primary text-primary" : "border-transparent text-muted-foreground hover:text-foreground"}`}>{id === "saved" ? "Salvos" : "Tarefas"}</button>)}
        </div>
        {isLoading && <p className="py-10 text-center text-sm text-muted-foreground">Carregando…</p>}
        {!isLoading && data.length === 0 && <div className="rounded-2xl border border-dashed border-border p-10 text-center"><Bookmark className="mx-auto mb-3 size-8 text-primary/60" /><p className="font-medium">{kind === "saved" ? "Nada salvo ainda" : "Nenhuma tarefa por enquanto"}</p><p className="mt-1 text-sm text-muted-foreground">Use o menu de uma mensagem para salvá-la ou transformá-la em tarefa.</p></div>}
        <div className="space-y-2">
          {data.map((item) => (
            <article key={item.id} className={`rounded-2xl border border-border bg-card/60 p-4 ${item.completed ? "opacity-65" : ""}`} data-testid={`saved-item-${item.id}`}>
              <div className="flex items-start gap-3">
                {kind === "task" && <button type="button" aria-label={item.completed ? "Reabrir tarefa" : "Concluir tarefa"} onClick={() => update.mutate({ id: item.id, body: { completed: !item.completed } })} className="mt-1 text-primary">{item.completed ? <Check className="size-5" /> : <Circle className="size-5" />}</button>}
                <div className="min-w-0 flex-1">
                  <input aria-label="Título" defaultValue={item.title} onBlur={(e) => e.target.value !== item.title && update.mutate({ id: item.id, body: { title: e.target.value } })} className={`w-full bg-transparent text-sm font-semibold outline-none ${item.completed ? "line-through" : ""}`} />
                  {item.note && <p className="mt-1 text-sm text-muted-foreground">{item.note}</p>}
                  <div className="mt-3 flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
                    {item.message_id && <span className="inline-flex items-center gap-1"><MessageSquareText className="size-3.5" />Mensagem</span>}
                    {kind === "task" && <label className="inline-flex items-center gap-1.5"><CalendarClock className="size-3.5" /><span>Prazo</span><input type="datetime-local" aria-label="Prazo da tarefa" value={item.due_at ? new Date(item.due_at).toISOString().slice(0, 16) : ""} onChange={(e) => update.mutate({ id: item.id, body: { due_at: e.target.value ? new Date(e.target.value).toISOString() : null } })} className="rounded border border-border bg-background px-1.5 py-1 text-xs" /></label>}
                    {item.message_id && item.channel_id && <a href={`/app/${item.channel_id}?m=${item.message_id}`} className="text-primary hover:underline">Abrir conversa</a>}
                  </div>
                </div>
                {kind === "saved" && <button type="button" aria-label="Transformar em tarefa" title="Transformar em tarefa" onClick={() => update.mutate({ id: item.id, body: { kind: "task" } })} className="rounded-lg p-2 text-muted-foreground hover:bg-primary/10 hover:text-primary"><ListTodo className="size-4" /></button>}
                <button type="button" aria-label="Remover" title="Remover" onClick={() => remove.mutate(item.id)} className="rounded-lg p-2 text-muted-foreground hover:bg-destructive/10 hover:text-destructive"><Trash2 className="size-4" /></button>
              </div>
            </article>
          ))}
        </div>
      </div>
    </ViewShell>
  );
}
