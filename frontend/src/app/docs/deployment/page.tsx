import { GuidePage, guideMetadata } from "../guide-page";
import { Deployment } from "../operations-guides";

export const metadata = guideMetadata("deployment");

export default function Page() {
  return (
    <GuidePage slug="deployment">
      <Deployment />
    </GuidePage>
  );
}
