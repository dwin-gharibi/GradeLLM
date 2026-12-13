import { GuidePage, guideMetadata } from "../guide-page";
import Chapter from "../agent-guide";

export const metadata = guideMetadata("agents");

export default function Page() {
  return (
    <GuidePage slug="agents">
      <Chapter />
    </GuidePage>
  );
}
