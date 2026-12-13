import { Skeleton } from "@/components/ui/Skeleton";

export default function Loading() {
  return (
    <div aria-busy="true" role="status">
      <span className="sr-only">Loading…</span>

      <div className="page-heading">
        <div>
          <Skeleton variant="line" className="mb-3" style={{ width: 130 }} />
          <Skeleton
            variant="line"
            className="mb-3"
            style={{ width: 200, height: 28 }}
          />
          <Skeleton variant="line" style={{ width: 280 }} />
        </div>
      </div>

      <Skeleton variant="line" className="mb-5" style={{ height: 34 }} />

      <div className="panel client-form">
        <Skeleton variant="line" className="mb-6" style={{ height: 34 }} />

        <div className="flex gap-3">
          <Skeleton variant="avatar" style={{ width: 30, height: 30 }} />
          <div className="w-full">
            <Skeleton variant="line" className="mb-2" style={{ width: 150 }} />
            <Skeleton variant="line" style={{ width: 240 }} />
          </div>
        </div>

        <div className="form-grid mt-6">
          <div className="full">
            <Skeleton variant="line" className="mb-2" style={{ width: 100 }} />
            <Skeleton variant="line" style={{ height: 50 }} />
          </div>
          <div>
            <Skeleton variant="line" className="mb-2" style={{ width: 80 }} />
            <Skeleton variant="line" style={{ height: 50 }} />
          </div>
          <div>
            <Skeleton variant="line" className="mb-2" style={{ width: 80 }} />
            <Skeleton variant="line" style={{ height: 50 }} />
          </div>
          <div className="full">
            <Skeleton variant="line" className="mb-2" style={{ width: 80 }} />
            <Skeleton variant="line" style={{ height: 50 }} />
          </div>
        </div>

        <div className="form-actions mt-6">
          <Skeleton variant="line" style={{ width: 100, height: 43 }} />
          <Skeleton variant="line" style={{ width: 130, height: 43 }} />
        </div>
      </div>
    </div>
  );
}
