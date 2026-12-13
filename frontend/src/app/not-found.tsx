import { Diagram } from "@/components/illustration";
import Link from "next/link";

export default function NotFound() {
  return (
    <div className="mx-auto max-w-xl py-16 text-center">
      <div className="panel px-6 py-8">
        <div className="mx-auto mb-4 h-[136px] max-w-xs">
          <Diagram inline scene="inspect" />
        </div>
        <h1 className="text-xl font-semibold text-ink">Page not found</h1>
        <p className="mt-2 text-[13px] leading-relaxed text-ink-muted">
          Check the link for a typo. The page may have moved or the link may
          have expired.
        </p>
        <Link
          href="/"
          className="mt-5 inline-block rounded-md bg-accent px-3 py-1.5 text-[12.5px] font-medium text-white shadow-elevate transition-all hover:brightness-110"
        >
          Return to GradeLLM
        </Link>
      </div>
    </div>
  );
}
