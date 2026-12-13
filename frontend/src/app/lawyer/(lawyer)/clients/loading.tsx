import { Skeleton } from "@/components/ui/Skeleton";

function ClientRowSkeleton() {
  return (
    <div className="client-row">
      <Skeleton variant="avatar" />
      <div className="flex flex-col gap-2">
        <Skeleton variant="line" style={{ width: "70%" }} />
        <Skeleton variant="line" style={{ width: "40%" }} />
      </div>
      <div className="flex flex-col gap-2">
        <Skeleton variant="line" style={{ width: "60%" }} />
        <Skeleton variant="line" style={{ width: "80%" }} />
      </div>
      <Skeleton variant="line" style={{ width: 60 }} />
      <Skeleton variant="line" style={{ width: 16 }} />
    </div>
  );
}

export default function Loading() {
  return (
    <div aria-busy="true" role="status">
      <span className="sr-only">Loading…</span>

      <div className="page-heading">
        <div>
          <Skeleton variant="line" className="mb-3" style={{ width: 120 }} />
          <Skeleton
            variant="line"
            className="mb-3"
            style={{ width: 170, height: 28 }}
          />
          <Skeleton variant="line" style={{ width: 280 }} />
        </div>
        <Skeleton variant="line" style={{ width: 120, height: 39 }} />
      </div>

      <Skeleton variant="line" className="mb-5" style={{ height: 34 }} />

      <div className="panel matters-panel">
        <div className="table-tools">
          <Skeleton variant="line" style={{ width: 350, height: 40 }} />
        </div>
        <div className="client-list">
          {[0, 1, 2, 3, 4].map((index) => (
            <ClientRowSkeleton key={index} />
          ))}
        </div>
      </div>
    </div>
  );
}
