import type { Metadata, Viewport } from "next";
import { headers } from "next/headers";

import "./globals.css";
import "./studio.css";
import "./disclosures.css";
import { mono, sans } from "./fonts";
import { ShortcutProvider } from "@/components/ui/shortcuts";
import { ToastProvider } from "@/components/ui/toast";
import { Shell } from "@/components/shell";
import { ThemeProvider, ThemeScript } from "@/components/theme";
import { SITE_ONLY } from "@/lib/site-mode";

export const metadata: Metadata = {
  title: { default: "GradeLLM, grade but lovely!", template: "%s · GradeLLM" },
  description:
    "Grade code, notebooks and documents with your own rubrics, tests and AI judges. Trace each score to its evidence before sharing results.",
  openGraph: {
    siteName: "GradeLLM",
    title: "GradeLLM, grade but lovely!",
    description:
      "Grade code, notebooks and reports with your rubric. Trace each deduction to a test, a line of code or a passage in the work.",
    type: "website",
  },
  icons: {
    icon: [{ url: "/mark.svg", type: "image/svg+xml" }],
    apple: "/mark.svg",
  },
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#fafafb" },
    { media: "(prefers-color-scheme: dark)", color: "#131417" },
  ],
};

export default async function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const nonce = (await headers()).get("x-nonce") ?? undefined;

  return (
    <html
      lang="en"
      suppressHydrationWarning
      className={`${sans.variable} ${mono.variable}`}
    >
      <head>
        <ThemeScript nonce={nonce} />
      </head>
      <body>
        <ThemeProvider>
          <ToastProvider>
            {SITE_ONLY ? (
              children
            ) : (
              <ShortcutProvider>
                <Shell>{children}</Shell>
              </ShortcutProvider>
            )}
          </ToastProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
