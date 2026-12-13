import { Skeleton } from "@/components/ui/Skeleton";

export default function Loading() {
  return (
    <div aria-busy="true" role="status">
      <span className="sr-only">Loading…</span>

      <div className="page-heading">
        <div>
          <Skeleton variant="line" className="mb-3" style={{ width: 110 }} />
          <Skeleton
            variant="line"
            className="mb-3"
            style={{ width: 210, height: 28 }}
          />
          <Skeleton variant="line" style={{ width: 300 }} />
        </div>
        <Skeleton variant="line" style={{ width: 120, height: 39 }} />
      </div>

      <Skeleton variant="line" className="mb-5" style={{ height: 34 }} />

      <div className="panel matters-panel">
        <div className="table-tools">
          <Skeleton variant="line" style={{ width: 350, height: 40 }} />
          <Skeleton variant="line" style={{ width: 190, height: 34 }} />
        </div>
        <div className="matters-table">
          {[0, 1, 2, 3, 4, 5].map((index) => (
            <Skeleton key={index} variant="table-row" className="mb-2" />
          ))}
        </div>
      </div>
    </div>
  );
}
