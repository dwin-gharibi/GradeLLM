import { GuidePage, guideMetadata } from "../guide-page";
import { Integrations } from "../operations-guides";

export const metadata = guideMetadata("integrations");

export default function Page() {
  return (
    <GuidePage slug="integrations">
      <Integrations />
    </GuidePage>
  );
}
