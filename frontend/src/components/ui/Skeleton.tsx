import type { HTMLAttributes } from "react";

export type SkeletonVariant = "line" | "card" | "table-row" | "avatar";

const variants: Record<SkeletonVariant, string> = {
  line: "h-4 w-full rounded",
  card: "h-32 w-full rounded-xl",
  "table-row": "h-12 w-full rounded-md",
  avatar: "h-10 w-10 rounded-full",
};

export function Skeleton({
  variant = "line",
  className = "",
  ...props
}: HTMLAttributes<HTMLDivElement> & { variant?: SkeletonVariant }) {
  return (
    <div
      aria-hidden="true"
      className={`animate-pulse bg-gray-200 ${variants[variant]} ${className}`}
      {...props}
    />
  );
}
