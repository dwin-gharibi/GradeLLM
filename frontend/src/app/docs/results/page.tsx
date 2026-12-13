import { GuidePage, guideMetadata } from "../guide-page";
import { Results } from "../grading-guides";

export const metadata = guideMetadata("results");

export default function Page() {
  return (
    <GuidePage slug="results">
      <Results />
    </GuidePage>
  );
}
