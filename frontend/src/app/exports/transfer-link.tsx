"use client";
import { ArrowDownUp, Download } from "lucide-react";
import Link from "next/link";
import { actionLink, useCohortAccess } from "@/components/cohort-controls";
import { allowed, datasets, type DatasetKey } from "./datasets";

export function TransferLink({ dataset }: { dataset: DatasetKey }) {
  const { can } = useCohortAccess();
  const entry = datasets.find((item) => item.key === dataset);
  if (!entry) return null;
  const access = allowed(entry, can);
  if (!access.read) return null;
  const Glyph = access.write ? ArrowDownUp : Download;
  return (
    <Link href={"/exports?dataset=" + dataset} className={actionLink}>
      <Glyph size={15} aria-hidden />
      {access.write ? "Import or export" : "Export"} {entry.title.toLowerCase()}
    </Link>
  );
}
