import type * as React from "react";

import { cn } from "@/lib/utils";

const DEFAULT_LOGO_SIZE = 20;
const LOGO_VIEWBOX = "0 0 64 64";

interface PortcullisLogoProps extends React.SVGProps<SVGSVGElement> {
  /** Size in pixels for the logo width and height. */
  size?: number;
}

/**
 * @description Renders the Portcullis SVG logo with theme-aware coloring.
 * @param props - Props for sizing, styling, and SVG attributes.
 * @returns The Portcullis logo SVG element.
 */
export function PortcullisLogo({
  size = DEFAULT_LOGO_SIZE,
  className,
  ...props
}: PortcullisLogoProps) {
  return (
    <svg
      viewBox={LOGO_VIEWBOX}
      width={size}
      height={size}
      role="img"
      aria-label="Portcullis logo"
      className={cn("text-foreground", className)}
      {...props}
    >
      <path
        fill="currentColor"
        d="M32 4C18.745 4 8 14.745 8 28V58H14V28C14 18.059 22.059 10 32 10C41.941 10 50 18.059 50 28V58H56V28C56 14.745 45.255 4 32 4Z"
      />
      <path fill="currentColor" d="M18 18H23V54L20.5 58L18 54V18Z" />
      <path fill="currentColor" d="M29.5 14H34.5V54L32 58L29.5 54V14Z" />
      <path fill="currentColor" d="M41 18H46V54L43.5 58L41 54V18Z" />
      <rect fill="currentColor" x="16" y="24" width="32" height="4" rx="0.5" />
      <rect fill="currentColor" x="16" y="36" width="32" height="4" rx="0.5" />
      <rect fill="currentColor" x="16" y="48" width="32" height="4" rx="0.5" />
      <rect fill="currentColor" x="4" y="56" width="14" height="4" rx="1" />
      <rect fill="currentColor" x="46" y="56" width="14" height="4" rx="1" />
      <path fill="currentColor" d="M32 2L27 8H37L32 2Z" />
    </svg>
  );
}
