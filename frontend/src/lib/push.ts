import { apiGet, apiPost } from "@/lib/api";

type PushConfig = { enabled: boolean; public_key: string };
type SubscriptionBody = { endpoint: string; expirationTime: number | null; keys: { p256dh: string; auth: string } };

function subscriptionBody(subscription: PushSubscription): SubscriptionBody {
  const json = subscription.toJSON();
  if (!json.endpoint || !json.keys?.p256dh || !json.keys.auth) throw new Error("O navegador retornou uma inscrição push inválida.");
  return { endpoint: json.endpoint, expirationTime: json.expirationTime ?? null, keys: { p256dh: json.keys.p256dh, auth: json.keys.auth } };
}

function applicationServerKey(value: string): Uint8Array<ArrayBuffer> {
  const padded = value.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(value.length / 4) * 4, "=");
  return Uint8Array.from(atob(padded), (character) => character.charCodeAt(0));
}

export async function getPushSubscription(): Promise<PushSubscription | null> {
  if (!("serviceWorker" in navigator) || !("PushManager" in window)) return null;
  const registration = await navigator.serviceWorker.register("/sw.js");
  return registration.pushManager.getSubscription();
}

export async function enablePushNotifications(): Promise<void> {
  if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
    throw new Error("Este navegador não oferece suporte a notificações push.");
  }
  const config = await apiGet<PushConfig>("/notifications/push/config");
  if (!config.enabled || !config.public_key) throw new Error("As notificações em segundo plano ainda não foram configuradas no servidor.");
  const permission = await Notification.requestPermission();
  if (permission !== "granted") throw new Error("Permita notificações nas configurações do navegador.");
  const registration = await navigator.serviceWorker.register("/sw.js");
  const subscription = await registration.pushManager.getSubscription() ?? await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: applicationServerKey(config.public_key) });
  await apiPost<{ ok: boolean }>("/notifications/push/subscribe", subscriptionBody(subscription));
}

export async function disablePushNotifications(): Promise<void> {
  const subscription = await getPushSubscription();
  if (!subscription) return;
  await apiPost<{ ok: boolean }>("/notifications/push/unsubscribe", subscriptionBody(subscription));
  await subscription.unsubscribe();
}
