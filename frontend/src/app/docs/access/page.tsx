import { GuidePage, guideMetadata } from "../guide-page";
import { AccessGuide } from "../people-guides";

export const metadata = guideMetadata("access");

export default function Page() {
  return (
    <GuidePage slug="access">
      <AccessGuide />
    </GuidePage>
  );
}
