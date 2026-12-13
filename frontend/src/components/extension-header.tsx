import { type ReactNode } from "react";
import clsx from "clsx";
import { Diagram } from "@/components/illustration";
import type { Scene } from "@/components/grading-scene";

export function SceneHeader({
  scene,
  children,
  className,
}: {
  scene: Scene;
  children: ReactNode;
  className?: string;
}) {
  return (
    <header className="scene-header relative grid items-center [overflow-wrap:anywhere]">
      <div className={clsx("scene-body relative min-w-0", className)}>
        {children}
      </div>
      <Diagram scene={scene} />
    </header>
  );
}

export function ExtensionHeader({
  scene,
  title,
  children,
  actions,
}: {
  scene: Scene;
  title: string;
  children: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <SceneHeader scene={scene}>
      <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
      <p className="mt-1.5 max-w-xl text-[13px] leading-relaxed text-ink-muted">
        {children}
      </p>
      {actions && (
        <div className="mt-3 flex flex-wrap items-center gap-2 text-[13px] font-medium">
          {actions}
        </div>
      )}
    </SceneHeader>
  );
}

export function FilterChip({
  active,
  children,
  onClick,
}: {
  active: boolean;
  children: ReactNode;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={clsx(
        "rounded-lg border px-3 py-2 text-[13px] font-medium",
        active
          ? "border-accent/40 bg-accent-soft text-accent"
          : "border-line bg-surface text-ink-muted hover:border-line-strong hover:text-ink",
      )}
    >
      {children}
    </button>
  );
}
