import { GuidePage, guideMetadata } from "../guide-page";
import { FirstGrade } from "../grading-guides";

export const metadata = guideMetadata("first-grade");

export default function Page() {
  return (
    <GuidePage slug="first-grade">
      <FirstGrade />
    </GuidePage>
  );
}
