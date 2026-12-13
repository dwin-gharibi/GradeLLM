import { GuidePage, guideMetadata } from "../guide-page";
import Chapter from "../sandbox-guide";

export const metadata = guideMetadata("sandboxes");

export default function Page() {
  return (
    <GuidePage slug="sandboxes">
      <Chapter />
    </GuidePage>
  );
}
