import { Icon } from "@/components/Icon";
import type { VerificationItemType } from "@/lib/profile/options";
import type { Dictionary } from "@/lib/i18n";

/** Verified badges only (never pending, rejected or expired items). */
export function VerificationBadges({
  badges,
  verifiedLawyer,
  copy,
}: {
  badges: readonly VerificationItemType[];
  verifiedLawyer: boolean;
  copy: Dictionary["profileV2"];
}) {
  if (badges.length === 0 && !verifiedLawyer) return null;
  return (
    <ul className="verify-badges" aria-label={copy.badgesTitle}>
      {verifiedLawyer ? (
        <li className="verify-badge main">
          <Icon name="check" size={13} />
          {copy.verifiedLawyer}
        </li>
      ) : null}
      {badges.map((badge) => (
        <li className="verify-badge" key={badge}>
          <Icon name="check" size={12} />
          {copy.badges[badge]}
        </li>
      ))}
    </ul>
  );
}
