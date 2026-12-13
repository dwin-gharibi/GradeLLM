"use client";

import { usePathname } from "next/navigation";
import { createContext, useEffect, useState } from "react";

import { AuthGuard } from "@/components/auth-guard";
import { CommandPalette } from "@/components/command-palette";
import { useAppearance } from "@/components/appearance";
import { Nav } from "@/components/nav";
import useSWR from "swr";
import { session, fetcher, type Me } from "@/lib/api";

const BARE = ["/signin", "/board/", "/me/"];

export const WorkspaceSession = createContext(false);

export function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  useEffect(() => {
    const changed = (event: StorageEvent) => {
      if (
        event.storageArea === localStorage &&
        (event.key === null ||
          ["gradellm.token", "gradellm.tenant"].includes(event.key))
      ) {
        window.location.reload();
      }
    };
    window.addEventListener("storage", changed);
    return () => window.removeEventListener("storage", changed);
  }, []);
  const [signedIn, setSignedIn] = useState(false);

  useEffect(() => {
    const sync = () => setSignedIn(session.isSignedIn());
    sync();
    window.addEventListener("gradellm:signout", sync);
    return () => window.removeEventListener("gradellm:signout", sync);
  }, [pathname]);

  useEffect(() => {
    if (signedIn || !session.isSignedIn()) {
      delete document.documentElement.dataset.openingDashboard;
    }
  }, [signedIn]);

  const bare =
    pathname === "/docs" ||
    pathname.startsWith("/docs/") ||
    BARE.some((prefix) => pathname.startsWith(prefix)) ||
    (!signedIn && (pathname === "/" || pathname.startsWith("/capabilities")));

  const { data: me } = useSWR<Me>(!bare && signedIn ? "/me/" : null, fetcher);
  const appearance = useAppearance(me?.console);
  if (bare && pathname === "/capabilities") {
    return <main id="main-content">{children}</main>;
  }
  if (bare) {
    return <>{children}</>;
  }

  return (
    <>
      <div className="workspace-shell min-h-screen lg:ps-[228px]">
        <a
          href="#main-content"
          className="sr-only z-[70] rounded bg-surface p-3 text-ink focus:not-sr-only focus:fixed focus:start-2 focus:top-2"
        >
          Skip to main content
        </a>
        <Nav me={me} appearance={appearance} />
        <main
          id="main-content"
          tabIndex={-1}
          className="mx-auto w-full max-w-[1460px] px-4 py-5 sm:px-6 lg:px-7 lg:py-6"
        >
          <WorkspaceSession.Provider value={signedIn}>
            <AuthGuard>{children}</AuthGuard>
          </WorkspaceSession.Provider>
        </main>
      </div>
      <CommandPalette me={me} />
    </>
  );
}
