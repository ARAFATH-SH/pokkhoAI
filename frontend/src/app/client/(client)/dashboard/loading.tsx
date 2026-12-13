import { Skeleton } from "@/components/ui/Skeleton";

function PanelHeadingSkeleton({ wide = false }: { wide?: boolean }) {
  return (
    <div className="panel-head">
      <div className="w-full">
        <Skeleton
          variant="line"
          className="mb-2"
          style={{ width: wide ? 180 : 140 }}
        />
        <Skeleton variant="line" style={{ width: wide ? 240 : 180 }} />
      </div>
      <Skeleton variant="line" style={{ width: 50, height: 24 }} />
    </div>
  );
}

function ProfileRowSkeleton() {
  return (
    <div className="flex items-center justify-between gap-4 py-2">
      <Skeleton variant="line" style={{ width: 70 }} />
      <Skeleton variant="line" style={{ width: 150 }} />
    </div>
  );
}

function ListRowSkeleton() {
  return (
    <div className="flex items-center gap-3 py-3">
      <Skeleton variant="avatar" />
      <div className="flex w-full flex-col gap-2">
        <Skeleton variant="line" style={{ width: "60%" }} />
        <Skeleton variant="line" style={{ width: "40%" }} />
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
          <Skeleton variant="line" className="mb-3" style={{ width: 110 }} />
          <Skeleton
            variant="line"
            className="mb-3"
            style={{ width: 230, height: 28 }}
          />
          <Skeleton variant="line" style={{ width: 280 }} />
        </div>
      </div>

      <Skeleton variant="line" className="mb-5" style={{ height: 34 }} />

      <div className="case-hero">
        <div className="w-full">
          <Skeleton variant="line" style={{ width: 130, height: 12 }} />
          <Skeleton
            variant="line"
            className="mt-3"
            style={{ width: 320, height: 32 }}
          />
          <Skeleton
            variant="line"
            className="mt-3"
            style={{ width: 240, height: 14 }}
          />
        </div>
        <Skeleton variant="line" style={{ width: 120, height: 60 }} />
      </div>

      <div className="case-layout">
        <div className="panel progress-panel">
          <PanelHeadingSkeleton wide />
          <div className="mt-8 flex items-center justify-between">
            {[0, 1, 2, 3, 4].map((index) => (
              <div
                key={index}
                className="flex flex-1 flex-col items-center gap-2"
              >
                <Skeleton variant="avatar" />
                <Skeleton variant="line" style={{ width: 60 }} />
              </div>
            ))}
          </div>
        </div>

        <div className="next-hearing">
          <Skeleton
            variant="card"
            style={{ width: 63, height: 67, borderRadius: 9 }}
          />
          <div className="w-full">
            <Skeleton variant="line" style={{ width: 90 }} />
            <Skeleton
              variant="line"
              className="mt-3"
              style={{ width: 180, height: 18 }}
            />
            <Skeleton
              variant="line"
              className="mt-3"
              style={{ width: 220 }}
            />
          </div>
        </div>

        <div className="panel lawyer-panel">
          <PanelHeadingSkeleton />
          <div className="profile-list mt-4">
            {[0, 1, 2].map((index) => (
              <ProfileRowSkeleton key={index} />
            ))}
          </div>
        </div>

        <div className="panel docs-panel">
          <PanelHeadingSkeleton />
          <div className="document-list mt-4">
            {[0, 1, 2].map((index) => (
              <ListRowSkeleton key={index} />
            ))}
          </div>
        </div>

        <div className="panel summaries-panel">
          <PanelHeadingSkeleton />
          <div className="summary-list mt-4">
            {[0, 1, 2].map((index) => (
              <ListRowSkeleton key={index} />
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
