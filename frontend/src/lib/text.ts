/** Up to two letters for an avatar: "Ana Silva" -> "AS", "ana" -> "AN". */
export function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  const first = parts[0] ?? "?";
  const last = parts[parts.length - 1] ?? "";
  const letters = parts.length > 1 ? first.slice(0, 1) + last.slice(0, 1) : first.slice(0, 2);
  return letters.toUpperCase();
}
