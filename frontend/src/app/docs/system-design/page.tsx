import { GuidePage, guideMetadata } from "../guide-page";
import Chapter from "../system-design-guide";

export const metadata = guideMetadata("system-design");

export default function Page() {
  return (
    <GuidePage slug="system-design">
      <Chapter />
    </GuidePage>
  );
}
