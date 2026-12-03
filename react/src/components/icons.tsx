// Line icons from the design. Decorative, so screen readers skip them.

import type { ReactNode } from "react";

type Props = { size?: number; color?: string };

function Svg({ size = 16, color = "currentColor", width = 2, children }: Props & { width?: number; children: ReactNode }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color}
      strokeWidth={width} strokeLinecap="round" strokeLinejoin="round">
      {children}
    </svg>
  );
}

export const Leaf = (p: Props) => (
  <Svg {...p}><path d="M4 20c0-9 6-15 16-16-1 10-7 16-16 16z" /><path d="M4 20l8-8" /></Svg>
);
export const Panel = (p: Props) => (
  <Svg {...p} width={1.8}><rect x="3" y="4" width="18" height="16" rx="3" /><path d="M9 4v16" /></Svg>
);
export const Pulse = (p: Props) => <Svg {...p}><path d="M3 12h4l3-8 4 16 3-8h4" /></Svg>;
export const Close = (p: Props) => <Svg {...p}><path d="M6 6l12 12M18 6L6 18" /></Svg>;
export const Plus = (p: Props) => <Svg {...p}><path d="M12 5v14M5 12h14" /></Svg>;
export const Send = (p: Props) => <Svg size={18} {...p}><path d="M5 12h14M13 6l6 6-6 6" /></Svg>;
export const Check = (p: Props) => <Svg {...p} width={2.4}><path d="M5 12l5 5 9-10" /></Svg>;
export const Clock = (p: Props) => <Svg {...p}><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></Svg>;
export const Lock = (p: Props) => <Svg {...p}><rect x="5" y="11" width="14" height="9" rx="2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" /></Svg>;
export const Star = (p: Props) => (
  <Svg {...p}><path d="M12 3l2.7 5.8 6.3.7-4.7 4.3 1.3 6.2L12 16.9 6.4 20l1.3-6.2L3 9.5l6.3-.7z" /></Svg>
);
export const Chat = (p: Props) => <Svg {...p}><path d="M4 5h16v11H9l-5 4z" /></Svg>;
export const Globe = (p: Props) => (
  <Svg {...p}><circle cx="12" cy="12" r="9" /><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18" /></Svg>
);
export const Cards = (p: Props) => (
  <Svg {...p}><rect x="3" y="5" width="7" height="14" rx="2" /><rect x="14" y="5" width="7" height="14" rx="2" /></Svg>
);

// The larger dish drawings on the cards, from the design.
function Dish({ color, size = 44, children }: { color: string; size?: number; children: ReactNode }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 48 48" fill="none" stroke={color}
      strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      {children}
    </svg>
  );
}

export const Pot = ({ color, size }: { color: string; size?: number }) => (
  <Dish color={color} size={size}>
    <path d="M8 22h32v8a10 10 0 0 1-10 10H18A10 10 0 0 1 8 30z" />
    <path d="M4 24h4M40 24h4M17 8c-2 3 2 5 0 8M24 6c-2 3 2 5 0 8M31 8c-2 3 2 5 0 8" />
  </Dish>
);
export const Layers = ({ color, size }: { color: string; size?: number }) => (
  <Dish color={color} size={size}>
    <rect x="6" y="30" width="36" height="8" rx="3" /><rect x="9" y="21" width="30" height="8" rx="3" />
    <rect x="12" y="12" width="24" height="8" rx="3" />
  </Dish>
);
export const Pan = ({ color, size }: { color: string; size?: number }) => (
  <Dish color={color} size={size}>
    <circle cx="20" cy="26" r="14" /><circle cx="20" cy="26" r="8" /><path d="M31 17l13-10" />
  </Dish>
);
