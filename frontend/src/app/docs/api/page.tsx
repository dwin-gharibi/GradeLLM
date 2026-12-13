import { GuidePage, guideMetadata } from "../guide-page";
import ApiReference from "../api-reference";

export const metadata = guideMetadata("api");

export default function Page() {
  return (
    <GuidePage slug="api">
      <ApiReference />
    </GuidePage>
  );
}
