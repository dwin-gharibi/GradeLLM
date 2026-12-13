import type { ComponentPropsWithoutRef } from "react";
import { SITE_ONLY } from "@/lib/site-mode";

export default function GuideLink(props: ComponentPropsWithoutRef<"a">) {
  const { href } = props;
  if (
    SITE_ONLY &&
    href?.startsWith("/") &&
    href !== "/" &&
    !/^\/docs(?:[/?#]|$)/.test(href)
  ) {
    if (href.startsWith("/api/")) {
      return (
        <>
          {props.children} <code>{href}</code>
        </>
      );
    }
    return <strong>{props.children}</strong>;
  }
  return <a {...props} />;
}
