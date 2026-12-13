import { GuidePage, guideMetadata } from "../guide-page";
import { TestDesign } from "../assessment-guides";

export const metadata = guideMetadata("tests");

export default function Page() {
  return (
    <GuidePage slug="tests">
      <TestDesign />
    </GuidePage>
  );
}
