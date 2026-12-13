import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

import { Card } from "@/components/primitives";

export const sheet = "panel min-w-0 space-y-5 p-4 sm:space-y-6 sm:p-6";
export const actions =
  "flex flex-wrap items-center justify-between gap-3 border-t border-line pt-5";

export function GradeSection({
  icon: Glyph,
  title,
  subtitle,
  action,
  children,
}: {
  icon: LucideIcon;
  title: string;
  subtitle?: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <Card
      flush
      className="[&+section]:border-t [&+section]:border-line [&+section]:pt-5 sm:[&+section]:pt-6"
      title={
        <span className="flex items-center gap-2">
          <Glyph size={18} className="text-accent" aria-hidden />
          {title}
        </span>
      }
      subtitle={subtitle}
      action={action}
    >
      {children}
    </Card>
  );
}
