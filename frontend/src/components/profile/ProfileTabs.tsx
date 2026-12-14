import Link from "next/link";
import { PROFILE_TABS, type ProfileTab } from "@/lib/profile/options";
import type { Dictionary } from "@/lib/i18n";

/** Tab links (server-rendered; each tab is its own URL so it works without JavaScript). */
export function ProfileTabs({ active, copy }: { active: ProfileTab; copy: Dictionary["profileV2"] }) {
  return (
    <nav className="profile-tabs" aria-label={copy.tabsLabel} id="profile-tab">
      {PROFILE_TABS.map((tab) => (
        <Link
          key={tab}
          href={`/profile?tab=${tab}`}
          className={tab === active ? "active" : ""}
          aria-current={tab === active ? "page" : undefined}
          scroll={false}
        >
          {copy.tabs[tab]}
        </Link>
      ))}
    </nav>
  );
}
