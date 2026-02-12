import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

/**
 * @description Merge class names with Tailwind conflict resolution.
 * @param inputs Class name values to merge.
 * @returns A single merged class name string.
 */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/**
 * @description Returns true when the UI is running on a local machine (localhost).
 * This is used to gate local-only developer UX (like the repo table on /search)
 * without relying on `import.meta.env.DEV` (which is false for `vite preview`).
 */
export function isLocalhost(): boolean {
  if (typeof window === "undefined") {
    return false;
  }

  const hostname = window.location.hostname;
  return hostname === "localhost" || hostname === "127.0.0.1" || hostname === "::1";
}

