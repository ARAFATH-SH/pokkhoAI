import { Skeleton } from "@/components/ui/Skeleton";

function HearingRowSkeleton() {
  return (
    <div className="hearing-row">
      <Skeleton variant="avatar" />
      <div className="flex w-full flex-col gap-2">
        <Skeleton variant="line" style={{ width: "70%" }} />
        <Skeleton variant="line" style={{ width: "45%" }} />
      </div>
      <Skeleton variant="line" style={{ width: 16 }} />
    </div>
  );
}

function ActivityRowSkeleton() {
  return (
    <div className="activity-item">
      <Skeleton
        variant="avatar"
        style={{ width: 34, height: 34, borderRadius: 9 }}
      />
      <div className="flex w-full flex-col gap-2">
        <Skeleton variant="line" style={{ width: "60%" }} />
        <Skeleton variant="line" style={{ width: "85%" }} />
        <Skeleton variant="line" style={{ width: "30%" }} />
      </div>
    </div>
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
            style={{ width: 260, height: 28 }}
          />
          <Skeleton variant="line" style={{ width: 220 }} />
        </div>
        <Skeleton variant="line" style={{ width: 120, height: 39 }} />
      </div>

      <Skeleton variant="line" className="mb-5" style={{ height: 34 }} />

      <div className="stats-grid">
        {[0, 1, 2].map((index) => (
          <Skeleton key={index} variant="card" style={{ height: 166 }} />
        ))}
      </div>

      <section className="dashboard-grid">
        <div className="panel">
          <div className="panel-head">
            <div className="w-full">
              <Skeleton
                variant="line"
                className="mb-2"
                style={{ width: 140 }}
              />
              <Skeleton variant="line" style={{ width: 200 }} />
            </div>
          </div>
          <div className="hearing-list">
            {[0, 1, 2].map((index) => (
              <HearingRowSkeleton key={index} />
            ))}
          </div>
        </div>

        <div className="panel activity-panel">
          <div className="panel-head">
            <div className="w-full">
              <Skeleton
                variant="line"
                className="mb-2"
                style={{ width: 140 }}
              />
              <Skeleton variant="line" style={{ width: 180 }} />
            </div>
          </div>
          <div className="activity-list">
            {[0, 1, 2].map((index) => (
              <ActivityRowSkeleton key={index} />
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}
