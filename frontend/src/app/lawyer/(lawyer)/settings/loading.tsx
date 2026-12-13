import { Skeleton } from "@/components/ui/Skeleton";

function PanelSkeleton({ rows = 3 }: { rows?: number }) {
  return (
    <section className="panel">
      <div className="panel-head">
        <div className="w-full">
          <Skeleton variant="line" className="mb-2" style={{ width: 140 }} />
          <Skeleton variant="line" style={{ width: 220 }} />
        </div>
      </div>
      <div className="mt-5 flex flex-col gap-3">
        {Array.from({ length: rows }).map((_, index) => (
          <div key={index} className="flex items-center justify-between gap-4">
            <Skeleton variant="line" style={{ width: 80 }} />
            <Skeleton variant="line" style={{ width: 150 }} />
          </div>
        ))}
      </div>
    </section>
  );
}

export default function Loading() {
  return (
    <div aria-busy="true" role="status">
      <span className="sr-only">Loading…</span>

      <div className="page-heading">
        <div>
          <Skeleton variant="line" className="mb-3" style={{ width: 90 }} />
          <Skeleton
            variant="line"
            className="mb-3"
            style={{ width: 200, height: 28 }}
          />
          <Skeleton variant="line" style={{ width: 280 }} />
        </div>
      </div>

      <Skeleton variant="line" className="mb-5" style={{ height: 34 }} />

      <div className="settings-grid">
        <PanelSkeleton rows={1} />
        <PanelSkeleton rows={5} />
        <PanelSkeleton rows={1} />
      </div>
    </div>
  );
}
