import { GuidePage, guideMetadata } from "../guide-page";
import { PipelineGuide } from "../automation-guides";

export const metadata = guideMetadata("pipelines");

export default function Page() {
  return (
    <GuidePage slug="pipelines">
      <PipelineGuide />
    </GuidePage>
  );
}
