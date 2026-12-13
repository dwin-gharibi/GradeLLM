import { GuidePage, guideMetadata } from "../guide-page";
import { CompareGuide } from "../review-guides";

export const metadata = guideMetadata("compare");

export default function Page() {
  return (
    <GuidePage slug="compare">
      <CompareGuide />
    </GuidePage>
  );
}
