import { GuidePage, guideMetadata } from "../guide-page";
import { IntegrityGuide } from "../review-guides";

export const metadata = guideMetadata("integrity");

export default function Page() {
  return (
    <GuidePage slug="integrity">
      <IntegrityGuide />
    </GuidePage>
  );
}
