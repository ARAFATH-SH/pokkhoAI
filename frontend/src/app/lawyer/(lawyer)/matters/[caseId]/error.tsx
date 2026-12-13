"use client";

import Link from "next/link";

/** Safety net: a failed data fetch shows this panel instead of crashing the layout. */
export default function MatterError({ reset }: { error: Error; reset: () => void }) {
  return (
    <div className="panel empty-state" role="alert">
      <h1>This case could not be loaded</h1>
      <p>Something went wrong while loading the case. Try again, or go back to your matters.</p>
      <button type="button" className="ghost-button" onClick={reset}>
        Try again
      </button>{" "}
      <Link className="ghost-button" href="/lawyer/matters">
        Back to matters
      </Link>
    </div>
  );
}
