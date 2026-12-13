import { GuidePage, guideMetadata } from "../guide-page";
import DeliveryGuide from "../delivery-guide";

export const metadata = guideMetadata("webhooks");

export default function Page() {
  return (
    <GuidePage slug="webhooks">
      <DeliveryGuide />
    </GuidePage>
  );
}
