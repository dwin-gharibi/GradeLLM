import { GuidePage, guideMetadata } from "../guide-page";
import OperationsRunbook from "../operations-runbook";

export const metadata = guideMetadata("troubleshooting");

export default function Page() {
  return (
    <GuidePage slug="troubleshooting">
      <OperationsRunbook />
    </GuidePage>
  );
}
