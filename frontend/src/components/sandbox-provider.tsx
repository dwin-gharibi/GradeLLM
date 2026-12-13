import { Cable, MonitorCog } from "lucide-react";
import type { SandboxProfile } from "@/lib/api";
import { BrandIcon } from "./brand-icon";

type Provider = SandboxProfile["provider"];

export const PROVIDERS = {
  docker: {
    title: "Docker",
    hint: "Use the built-in Docker runner on a grading worker.",
  },
  opensandbox: {
    title: "OpenSandbox",
    hint: "Connect to an approved OpenSandbox target.",
  },
  cubesandbox: {
    title: "CubeSandbox",
    hint: "Use your operator’s CubeSandbox environment.",
  },
  kubernetes: {
    title: "Kubernetes",
    hint: "Run reviewer sessions on a managed cluster.",
  },
  vm: {
    title: "Virtual machine",
    hint: "Use an isolated VM supplied by your operator.",
  },
  custom: {
    title: "Custom",
    hint: "Select a registered driver for another runtime.",
  },
} satisfies Record<Provider, { title: string; hint: string }>;

export function ProviderMark({
  provider,
  size = 40,
}: {
  provider: Provider;
  size?: number;
}) {
  const Icon =
    provider === "vm" ? MonitorCog : provider === "custom" ? Cable : null;
  return (
    <span
      data-provider={provider}
      aria-hidden
      style={{ width: size, height: size }}
      className="inline-grid shrink-0 place-items-center rounded-lg align-middle data-[provider=vm]:bg-accent-soft data-[provider=vm]:text-accent data-[provider=custom]:bg-surface-muted data-[provider=custom]:text-ink-muted [&_img]:p-[10%]"
    >
      {Icon ? (
        <Icon size={Math.round(size * 0.6)} strokeWidth={1.7} />
      ) : (
        <BrandIcon name={provider} size={size} />
      )}
    </span>
  );
}
