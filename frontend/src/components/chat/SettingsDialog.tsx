import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiPatch, errorMessage } from "@/lib/api";
import type { ProfilePreferencesIn, UserOut } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { EmojiPicker } from "./EmojiPicker";

export function SettingsDialog({ open, onOpenChange, me }: { open: boolean; onOpenChange: (open: boolean) => void; me: UserOut }) {
  const qc = useQueryClient();
  const [nameEmoji, setNameEmoji] = useState(me.name_emoji ?? "");

  useEffect(() => {
    if (!open) return;
    setNameEmoji(me.name_emoji ?? "");
  }, [me.name_emoji, me.user_id, open]);

  const save = useMutation({
    mutationFn: () => apiPatch<UserOut>("/me/preferences", { name_emoji: nameEmoji.trim() } satisfies ProfilePreferencesIn),
    onSuccess: (user) => {
      qc.setQueryData(["me"], user);
      qc.invalidateQueries({ queryKey: ["users"] });
      toast.success("Preferências salvas");
      onOpenChange(false);
    },
    onError: (error) => {
      toast.error(errorMessage(error));
    },
  });

  const handleOpenChange = (nextOpen: boolean) => {
    onOpenChange(nextOpen);
  };

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent className="sm:max-w-lg" data-testid="profile-settings-dialog">
        <DialogHeader>
          <DialogTitle className="font-heading">Personalizar perfil</DialogTitle>
          <DialogDescription>Personalize como seu nome aparece neste workspace.</DialogDescription>
        </DialogHeader>

        <div className="space-y-5">
          <div className="space-y-2">
            <Label htmlFor="name-emoji">Emoji ao lado do nome</Label>
            <div className="flex gap-2">
              <EmojiPicker onPick={setNameEmoji} testid="profile-name-emoji-picker" trigger={<Button type="button" variant="outline" aria-label="Escolher emoji para o nome" title="Escolher emoji"><span className="text-lg">{nameEmoji.trim() || "😀"}</span><span className="hidden sm:inline">Escolher</span></Button>} />
              <Input id="name-emoji" value={nameEmoji} maxLength={8} onChange={(event) => setNameEmoji(event.target.value)} placeholder="✨" className="w-24 text-center text-lg" data-testid="profile-name-emoji-input" />
              <div className="flex min-w-0 flex-1 items-center rounded-xl border border-border bg-muted/40 px-3 text-sm" data-testid="profile-name-preview">
                {nameEmoji.trim() && <span className="mr-2">{nameEmoji.trim()}</span>}{me.name}
              </div>
              {nameEmoji && <Button type="button" variant="ghost" onClick={() => setNameEmoji("")} aria-label="Remover emoji">Limpar</Button>}
            </div>
            <p className="text-xs text-muted-foreground">O emoji aparece junto ao seu nome para as outras pessoas do workspace.</p>
          </div>

        </div>

        <DialogFooter>
          <Button variant="ghost" onClick={() => handleOpenChange(false)}>Cancelar</Button>
          <Button onClick={() => save.mutate()} disabled={save.isPending} data-testid="profile-settings-save-btn">Salvar preferências</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
