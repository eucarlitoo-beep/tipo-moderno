import { useEffect, useRef, useState } from "react";
import { Mic, MicOff, PhoneOff, Video, VideoOff } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { apiPost, apiGet } from "@/lib/api";
import type { ChannelOut } from "@/lib/types";

type Signal = { description?: RTCSessionDescriptionInit; candidate?: RTCIceCandidateInit };
export function CallDialog({ channel, video, open, onOpenChange }: { channel: ChannelOut; video: boolean; open: boolean; onOpenChange: (open: boolean) => void }) {
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState("");
  const [muted, setMuted] = useState(false);
  const [cameraOn, setCameraOn] = useState(video);
  const [streams, setStreams] = useState<Record<string, MediaStream>>({});
  const socketRef = useRef<WebSocket | null>(null);
  const localStream = useRef<MediaStream | null>(null);
  const peers = useRef(new Map<string, RTCPeerConnection>());
  const pendingCandidates = useRef(new Map<string, RTCIceCandidateInit[]>());
  const localVideo = useRef<HTMLVideoElement>(null);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    let iceServers: RTCIceServer[] = [{ urls: "stun:stun.l.google.com:19302" }];
    const send = (payload: object) => { if (socketRef.current?.readyState === WebSocket.OPEN) socketRef.current.send(JSON.stringify(payload)); };
    const newPeer = (target: string) => {
      const existing = peers.current.get(target);
      if (existing) return existing;
      const pc = new RTCPeerConnection({ iceServers });
      peers.current.set(target, pc);
      localStream.current?.getTracks().forEach((track) => pc.addTrack(track, localStream.current!));
      pc.onicecandidate = (event) => { if (event.candidate) send({ type: "call.signal", channel_id: channel.id, target_user_id: target, signal: { candidate: event.candidate.toJSON() } }); };
      pc.ontrack = (event) => { const stream = event.streams[0]; if (stream) setStreams((old) => ({ ...old, [target]: stream })); };
      pc.onconnectionstatechange = () => { if (["failed", "closed"].includes(pc.connectionState)) setStreams((old) => { const { [target]: _, ...rest } = old; return rest; }); };
      return pc;
    };
    const begin = async () => {
      try {
        const config = await apiGet<{ ice_servers: RTCIceServer[] }>("/calls/ice-servers");
        if (config.ice_servers?.length) iceServers = config.ice_servers;
        const { ticket } = await apiPost<{ ticket: string }>("/ws-ticket");
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: video ? { width: { ideal: 1280 }, height: { ideal: 720 } } : false });
        if (cancelled) { stream.getTracks().forEach((track) => track.stop()); return; }
        localStream.current = stream;
        if (localVideo.current) localVideo.current.srcObject = stream;
        const proto = location.protocol === "https:" ? "wss" : "ws";
        const socket = new WebSocket(`${proto}://${location.host}/api/ws?ticket=${encodeURIComponent(ticket)}`);
        socketRef.current = socket;
        socket.onopen = () => { if (!cancelled) { setConnected(true); send({ type: "call.join", channel_id: channel.id, media: video ? "video" : "audio" }); } };
        socket.onmessage = async (event) => {
          const data = JSON.parse(event.data) as Record<string, unknown>;
          if (data.type === "call.error") { setError(String(data.message)); return; }
          if (data.type === "call.joined") {
            for (const target of (data.peers as string[] ?? [])) {
              const pc = newPeer(target);
              const offer = await pc.createOffer();
              await pc.setLocalDescription(offer);
              send({ type: "call.signal", channel_id: channel.id, target_user_id: target, signal: { description: pc.localDescription } });
            }
          }
          if (data.type === "call.peer_left") setStreams((old) => { const { [String(data.user_id)]: _, ...rest } = old; return rest; });
          if (data.type === "call.signal") {
            const target = String(data.from_user_id);
            const signal = data.signal as Signal;
            const pc = newPeer(target);
            if (signal.description) {
              await pc.setRemoteDescription(signal.description);
              for (const candidate of pendingCandidates.current.get(target) ?? []) await pc.addIceCandidate(candidate);
              pendingCandidates.current.delete(target);
              if (signal.description.type === "offer") {
                const answer = await pc.createAnswer();
                await pc.setLocalDescription(answer);
                send({ type: "call.signal", channel_id: channel.id, target_user_id: target, signal: { description: pc.localDescription } });
              }
            }
            if (signal.candidate) {
              if (pc.remoteDescription) await pc.addIceCandidate(signal.candidate);
              else pendingCandidates.current.set(target, [...(pendingCandidates.current.get(target) ?? []), signal.candidate]);
            }
          }
        };
        socket.onerror = () => setError("Não foi possível conectar à sinalização da chamada.");
        socket.onclose = () => setConnected(false);
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "Não foi possível iniciar a chamada. Verifique as permissões do microfone e da câmera.");
      }
    };
    void begin();
    return () => {
      cancelled = true;
      if (socketRef.current?.readyState === WebSocket.OPEN) socketRef.current.send(JSON.stringify({ type: "call.leave", channel_id: channel.id }));
      socketRef.current?.close(); socketRef.current = null;
      peers.current.forEach((pc) => pc.close()); peers.current.clear();
      localStream.current?.getTracks().forEach((track) => track.stop()); localStream.current = null;
      setStreams({}); setConnected(false); setError("");
    };
  }, [channel.id, open, video]);

  useEffect(() => { if (localVideo.current && localStream.current) localVideo.current.srcObject = localStream.current; }, [streams]);
  const toggleMic = () => { const track = localStream.current?.getAudioTracks()[0]; if (track) { track.enabled = !track.enabled; setMuted(!track.enabled); } };
  const toggleCamera = () => { const track = localStream.current?.getVideoTracks()[0]; if (track) { track.enabled = !track.enabled; setCameraOn(track.enabled); } };

  return <Dialog open={open} onOpenChange={onOpenChange}><DialogContent className="max-w-4xl border-primary/20 bg-card p-4" data-testid="call-dialog"><DialogTitle>{video ? "Chamada de vídeo" : "Chamada de áudio"} · #{channel.name}</DialogTitle>
    <div className="grid min-h-56 gap-3 sm:grid-cols-2">{video && <video ref={localVideo} autoPlay muted playsInline className="aspect-video w-full rounded-xl bg-black object-cover" />}{Object.entries(streams).map(([id, stream]) => <video key={id} autoPlay playsInline ref={(node) => { if (node && node.srcObject !== stream) node.srcObject = stream; }} className="aspect-video w-full rounded-xl bg-black object-cover" aria-label={`Participante ${id}`} />)}{!video && <div className="grid min-h-56 place-items-center rounded-xl bg-muted text-sm text-muted-foreground">{Object.keys(streams).length ? `${Object.keys(streams).length} participante(s) na chamada` : "Aguardando participantes…"}</div>}</div>
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}<p className="text-xs text-muted-foreground">{connected ? "Conectado à chamada" : "Conectando…"} · Até 8 pessoas</p>
    <div className="flex justify-center gap-2"><Button variant="outline" aria-label={muted ? "Ativar microfone" : "Silenciar microfone"} onClick={toggleMic}>{muted ? <MicOff /> : <Mic />} Microfone</Button>{video && <Button variant="outline" aria-label={cameraOn ? "Desligar câmera" : "Ligar câmera"} onClick={toggleCamera}>{cameraOn ? <Video /> : <VideoOff />} Câmera</Button>}<Button variant="destructive" onClick={() => onOpenChange(false)}><PhoneOff /> Sair</Button></div>
  </DialogContent></Dialog>;
}
