/**
 * Design tokens as typed constants for runtime use (colors, typography,
 * spacing, radius, motion). CSS variables live in `src/app/globals.css`;
 * these mirror them for JS contexts (charts, inline styles, tests).
 */

export const colors = {
  background: "#08090D",
  surface: "#0F1117",
  elevated: "#151821",
  border: "#242833",
  foreground: "#F5F7FA",
  secondary: "#9AA3B2",
  muted: "#687181",
  accent: "#7C5CFF",
  accentSecondary: "#4F8CFF",
} as const;

export const typography = {
  display: "56px",
  title: "32px",
  section: "22px",
  cardTitle: "16px",
  body: "14px",
  meta: "12.5px",
} as const;

export const spacing = {
  xs: 4,
  sm: 8,
  md: 16,
  lg: 24,
  xl: 32,
  "2xl": 48,
} as const;

export const radius = {
  sm: 6,
  md: 10,
  lg: 14,
} as const;

export const motion = {
  fast: 150,
  base: 200,
  slow: 250,
} as const;
