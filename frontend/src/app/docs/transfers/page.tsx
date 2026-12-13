import { GuidePage, guideMetadata } from "../guide-page";
import Chapter from "../transfer-guide";

export const metadata = guideMetadata("transfers");

export default function Page() {
  return (
    <GuidePage slug="transfers">
      <Chapter />
    </GuidePage>
  );
}
