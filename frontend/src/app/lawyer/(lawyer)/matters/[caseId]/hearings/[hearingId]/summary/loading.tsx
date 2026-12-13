import { Skeleton } from "@/components/ui/Skeleton";

function SectionSkeleton() {
  return (
    <section className="border-t border-[color:var(--color-border)] pt-4 first:border-0 first:pt-0">
      <Skeleton variant="line" style={{ width: 140 }} />
      <Skeleton variant="line" className="mt-2" style={{ width: "100%" }} />
      <Skeleton variant="line" className="mt-2" style={{ width: "80%" }} />
    </section>
  );
}

export default function Loading() {
  return (
    <div aria-busy="true" role="status">
      <span className="sr-only">Loading…</span>

      <Skeleton
        variant="line"
        className="mb-6"
        style={{ width: 130, height: 16 }}
      />

      <article className="panel mx-auto max-w-[840px] p-6 sm:p-10">
        <header className="border-b-2 border-[color:var(--color-ink)] pb-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Skeleton variant="line" style={{ width: 110, height: 12 }} />
            <Skeleton variant="line" style={{ width: 90, height: 24 }} />
          </div>
          <Skeleton
            variant="line"
            className="mt-6"
            style={{ width: 90, height: 12 }}
          />
          <Skeleton
            variant="line"
            className="mt-3"
            style={{ width: 320, height: 32 }}
          />
          <Skeleton
            variant="line"
            className="mt-3"
            style={{ width: 260, height: 14 }}
          />
        </header>

        <div className="mt-5 grid gap-3 sm:grid-cols-2">
          {[0, 1, 2, 3].map((index) => (
            <div key={index}>
              <Skeleton variant="line" style={{ width: 70 }} />
              <Skeleton
                variant="line"
                className="mt-2"
                style={{ width: 140 }}
              />
            </div>
          ))}
        </div>

        <div className="mt-5 flex flex-wrap items-center gap-2 border-b border-[color:var(--color-border)] pb-5">
          <Skeleton variant="line" style={{ width: 110, height: 35 }} />
          <Skeleton variant="line" style={{ width: 130, height: 35 }} />
          <Skeleton variant="line" style={{ width: 120, height: 35 }} />
        </div>

        <div className="mt-5 grid gap-5">
          {[0, 1, 2, 3, 4].map((index) => (
            <SectionSkeleton key={index} />
          ))}
        </div>
      </article>
    </div>
  );
}
