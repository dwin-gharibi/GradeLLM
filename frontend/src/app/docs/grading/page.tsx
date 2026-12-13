import { GuidePage, guideMetadata } from "../guide-page";
import { Grading } from "../grading-guides";

export const metadata = guideMetadata("grading");

export default function Page() {
  return (
    <GuidePage slug="grading">
      <Grading />
    </GuidePage>
  );
}
