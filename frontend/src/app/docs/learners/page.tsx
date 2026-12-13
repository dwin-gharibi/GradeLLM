import { GuidePage, guideMetadata } from "../guide-page";
import { LearnerGuide } from "../people-guides";

export const metadata = guideMetadata("learners");

export default function Page() {
  return (
    <GuidePage slug="learners">
      <LearnerGuide />
    </GuidePage>
  );
}
