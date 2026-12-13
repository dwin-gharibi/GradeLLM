import { GuidePage, guideMetadata } from "../guide-page";
import { ExportGuide } from "../reference-guides";

export const metadata = guideMetadata("exports");

export default function Page() {
  return (
    <GuidePage slug="exports">
      <ExportGuide />
    </GuidePage>
  );
}
