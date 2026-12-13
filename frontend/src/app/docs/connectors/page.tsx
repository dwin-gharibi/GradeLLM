import { GuidePage, guideMetadata } from "../guide-page";
import Chapter from "../connector-guide";

export const metadata = guideMetadata("connectors");

export default function Page() {
  return (
    <GuidePage slug="connectors">
      <Chapter />
    </GuidePage>
  );
}
