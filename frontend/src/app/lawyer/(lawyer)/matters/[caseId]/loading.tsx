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
          <Skeleton variant="line" style={{ width: 160, height: 12 }} />
          <Skeleton
            variant="line"
            className="mt-3"
            style={{ width: 320, height: 32 }}
          />
          <Skeleton
            variant="line"
            className="mt-3"
            style={{ width: 220, height: 14 }}
          />
          <Skeleton
            variant="line"
            className="mt-2"
            style={{ width: 180, height: 14 }}
          />
        </div>
        <Skeleton
          variant="card"
          style={{ width: 200, height: 110, borderRadius: 10 }}
        />
      </div>

      <Skeleton variant="line" className="my-5" style={{ height: 34 }} />

      <div className="case-layout">
        <div className="panel progress-panel">
          <div className="panel-head">
            <div className="w-full">
              <Skeleton
                variant="line"
                className="mb-2"
                style={{ width: 160 }}
              />
              <Skeleton variant="line" style={{ width: 220 }} />
            </div>
            <Skeleton variant="line" style={{ width: 50, height: 24 }} />
          </div>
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

        <div className="panel">
          <div className="flex gap-2">
            <Skeleton variant="line" style={{ width: 90, height: 34 }} />
            <Skeleton variant="line" style={{ width: 90, height: 34 }} />
          </div>
          <div className="panel-head mt-5">
            <div className="w-full">
              <Skeleton
                variant="line"
                className="mb-2"
                style={{ width: 180 }}
              />
              <Skeleton variant="line" style={{ width: 240 }} />
            </div>
          </div>
          <div className="mt-4 flex flex-col gap-3">
            {[0, 1, 2].map((index) => (
              <div
                key={index}
                className="flex items-center gap-3 border-t border-[color:var(--color-border)] pt-3"
              >
                <Skeleton variant="avatar" />
                <div className="flex w-full flex-col gap-2">
                  <Skeleton variant="line" style={{ width: "60%" }} />
                  <Skeleton variant="line" style={{ width: "40%" }} />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
