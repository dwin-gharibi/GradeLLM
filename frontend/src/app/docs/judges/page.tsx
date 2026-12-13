import { GuidePage, guideMetadata } from "../guide-page";
import { JudgePanels } from "../assessment-guides";

export const metadata = guideMetadata("judges");

export default function Page() {
  return (
    <GuidePage slug="judges">
      <JudgePanels />
    </GuidePage>
  );
}
