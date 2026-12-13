"use client";

import Link from "next/link";
import { useLinkStatus } from "next/link";
import type { ReactNode } from "react";

export function PendingLink({
  href,
  className,
  children,
  pendingText,
}: {
  href: string;
  className?: string;
  children: ReactNode;
  pendingText: string;
}) {
  return (
    <Link href={href} className={className}>
      <PendingLinkLabel>{children}</PendingLinkLabel>
      <PendingIndicator text={pendingText} />
    </Link>
  );
}

function PendingLinkLabel({ children }: { children: ReactNode }) {
  const { pending } = useLinkStatus();
  return pending ? null : <>{children}</>;
}

function PendingIndicator({ text }: { text: string }) {
  const { pending } = useLinkStatus();
  return pending ? (
    <span className="inline-flex items-center gap-1" role="status">
      <span className="long-action-spinner" aria-hidden="true" />
      {text}
    </span>
  ) : null;
}
