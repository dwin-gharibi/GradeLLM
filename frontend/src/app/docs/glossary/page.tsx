import { GuidePage, guideMetadata } from "../guide-page";
import { Glossary } from "../reference-guides";

export const metadata = guideMetadata("glossary");

export default function Page() {
  return (
    <GuidePage slug="glossary">
      <Glossary />
    </GuidePage>
  );
}
