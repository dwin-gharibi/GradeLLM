import { GuidePage, guideMetadata } from "../guide-page";
import { Inputs } from "../grading-guides";

export const metadata = guideMetadata("inputs");

export default function Page() {
  return (
    <GuidePage slug="inputs">
      <Inputs />
    </GuidePage>
  );
}
