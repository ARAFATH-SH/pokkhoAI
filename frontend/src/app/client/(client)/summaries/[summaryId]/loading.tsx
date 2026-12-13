import { Skeleton } from "@/components/ui/Skeleton";

export default function Loading() {
  return (
    <div aria-busy="true" role="status">
      <span className="sr-only">Loading…</span>

      <Skeleton
        variant="line"
        className="mb-6"
        style={{ width: 130, height: 16 }}
      />

      <div className="page-heading">
        <div>
          <Skeleton variant="line" className="mb-3" style={{ width: 90 }} />
          <Skeleton
            variant="line"
            className="mb-3"
            style={{ width: 300, height: 28 }}
          />
          <Skeleton variant="line" style={{ width: 240 }} />
        </div>
      </div>

      <Skeleton variant="line" className="mb-5" style={{ height: 34 }} />

      <article className="panel summary-detail">
        <div className="summary-meta">
          <Skeleton variant="line" style={{ width: 72, height: 20 }} />
          <Skeleton variant="line" style={{ width: 100 }} />
        </div>

        <div className="mt-5 grid gap-5">
          {[0, 1, 2, 3].map((index) => (
            <section
              key={index}
              className="border-t border-[color:var(--color-border)] pt-4 first:border-0 first:pt-0"
            >
              <Skeleton variant="line" style={{ width: 140 }} />
              <Skeleton
                variant="line"
                className="mt-2"
                style={{ width: "100%" }}
              />
              <Skeleton
                variant="line"
                className="mt-2"
                style={{ width: "65%" }}
              />
            </section>
          ))}
        </div>

        <Skeleton
          variant="card"
          className="mt-6"
          style={{ height: 70, borderRadius: 8 }}
        />

        <Skeleton
          variant="line"
          className="mt-4"
          style={{ width: 140, height: 36 }}
        />
      </article>
    </div>
  );
}
