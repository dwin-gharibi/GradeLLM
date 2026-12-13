import { GuidePage, guideMetadata } from "../guide-page";
import CourseWorkflow from "../course-workflow";

export const metadata = guideMetadata("course");

export default function Page() {
  return (
    <GuidePage slug="course">
      <CourseWorkflow />
    </GuidePage>
  );
}
