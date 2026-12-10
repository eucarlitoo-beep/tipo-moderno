export const TYPEFACES = [
  { id: "inter", label: "Inter", description: "Clara e equilibrada", sample: "Inter Variable" },
  { id: "manrope", label: "Manrope", description: "Geométrica e acolhedora", sample: "Manrope Variable" },
  { id: "sora", label: "Sora", description: "Moderna e expressiva", sample: "Sora Variable" },
  { id: "editorial", label: "Editorial", description: "Títulos com estilo de revista", sample: "Newsreader Variable" },
] as const;

export type TypefaceId = (typeof TYPEFACES)[number]["id"];

function storageKey(userId: string) {
  return `nexus:typography:${userId}`;
}

export function getTypeface(userId: string): TypefaceId {
  if (typeof localStorage === "undefined") return "inter";
  const saved = localStorage.getItem(storageKey(userId));
  return TYPEFACES.some((typeface) => typeface.id === saved) ? (saved as TypefaceId) : "inter";
}

export function applyTypeface(typeface: TypefaceId) {
  if (typeof document !== "undefined") document.documentElement.dataset.typeface = typeface;
}

export function saveTypeface(userId: string, typeface: TypefaceId) {
  if (typeof localStorage !== "undefined") localStorage.setItem(storageKey(userId), typeface);
  applyTypeface(typeface);
}
