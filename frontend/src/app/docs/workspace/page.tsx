import { GuidePage, guideMetadata } from "../guide-page";
import { Workspace } from "../operations-guides";

export const metadata = guideMetadata("workspace");

export default function Page() {
  return (
    <GuidePage slug="workspace">
      <Workspace />
    </GuidePage>
  );
}
