import { GuidePage, guideMetadata } from "../guide-page";
import MultipartGuide from "../multipart-guide";

export const metadata = guideMetadata("multipart");

export default function Page() {
  return (
    <GuidePage slug="multipart">
      <MultipartGuide />
    </GuidePage>
  );
}
