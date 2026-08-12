/**
 * MAHA design system (UI/UX spec §4, Master §19).
 * Directory contract:
 *   tokens/     — design tokens (colors, typography, spacing, motion)
 *   components/ — reusable primitives (Button, Input, Dialog, ...)
 *   patterns/   — layout & interaction patterns
 *   icons/      — icon compositions
 *   lib/        — design-system utilities (ephemeral, not committed)
 */
export const designSystem = {
  name: "maha",
  version: "0.1.0",
} as const;

export { cn } from "@/lib/utils";