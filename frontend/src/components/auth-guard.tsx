"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Loading } from "@/components/primitives";
import { session } from "@/lib/api";

const PUBLIC = ["/signin", "/capabilities"];

export function AuthGuard({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const isPublic =
    pathname === "/" || PUBLIC.some((prefix) => pathname.startsWith(prefix));
  const [allowed, setAllowed] = useState<boolean | null>(
    isPublic ? true : null,
  );

  useEffect(() => {
    function checkSession() {
      if (isPublic || session.isSignedIn()) {
        setAllowed(true);
      } else {
        setAllowed(false);
        router.replace(`/signin?next=${encodeURIComponent(pathname)}`);
      }
    }
    checkSession();
    window.addEventListener("gradellm:signout", checkSession);
    return () => window.removeEventListener("gradellm:signout", checkSession);
  }, [isPublic, pathname, router]);

  if (allowed === null) return <Loading label="Opening workspace" />;
  return allowed ? <>{children}</> : null;
}
