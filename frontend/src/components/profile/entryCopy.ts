import type { RepeatableCopy } from "@/components/profile/RepeatableEntries";
import type { Dictionary } from "@/lib/i18n";

/** Button and message labels for the repeatable-entries editor. */
export function entryCopy(copy: Dictionary["profileV2"]): RepeatableCopy {
  return {
    add: copy.addEntry,
    remove: copy.removeEntry,
    empty: copy.noEntries,
    problem: copy.entryProblem,
    maxReached: copy.maxReached,
  };
}
