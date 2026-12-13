import { GuidePage, guideMetadata } from "../guide-page";
import { GatewayGuide } from "../automation-guides";

export const metadata = guideMetadata("gateway");

export default function Page() {
  return (
    <GuidePage slug="gateway">
      <GatewayGuide />
    </GuidePage>
  );
}
