"use client";
import dynamic from "next/dynamic";
import { useContext } from "react";
import { LandingPage } from "@/components/landing";
import { Loading } from "@/components/primitives";
import { WorkspaceSession } from "@/components/shell";
import { SITE_ONLY } from "@/lib/site-mode";
const DashboardPage = dynamic(() => import("@/components/dashboard"), {
  loading: () => <Loading label="Opening dashboard" />,
});
export default function HomePage() {
  const signedIn = useContext(WorkspaceSession);
  if (SITE_ONLY || !signedIn) return <LandingPage />;
  return <DashboardPage />;
}
