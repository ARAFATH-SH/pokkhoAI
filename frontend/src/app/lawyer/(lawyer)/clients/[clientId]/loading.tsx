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

      <div className="case-hero">
        <div className="w-full">
          <Skeleton variant="line" style={{ width: 110, height: 12 }} />
          <Skeleton
            variant="line"
            className="mt-3"
            style={{ width: 260, height: 32 }}
          />
          <Skeleton
            variant="line"
            className="mt-3"
            style={{ width: 240, height: 14 }}
          />
        </div>
        <Skeleton
          variant="card"
          style={{ width: 110, height: 60, borderRadius: 10 }}
        />
      </div>

      <Skeleton variant="line" className="my-5" style={{ height: 34 }} />

      <div className="panel matters-panel">
        <div className="panel-head padded">
          <div className="w-full">
            <Skeleton variant="line" className="mb-2" style={{ width: 160 }} />
            <Skeleton variant="line" style={{ width: 220 }} />
          </div>
          <Skeleton variant="line" style={{ width: 140, height: 39 }} />
        </div>
        <div className="client-case-table">
          <div className="table-row table-header">
            {[0, 1, 2, 3].map((index) => (
              <Skeleton key={index} variant="line" style={{ width: "70%" }} />
            ))}
          </div>
          {[0, 1, 2].map((index) => (
            <Skeleton key={index} variant="table-row" className="mb-2" />
          ))}
        </div>
      </div>
    </div>
  );
}
