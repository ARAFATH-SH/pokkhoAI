import type { ClientLawyerProfile } from "@/lib/api/clientLawyers";
import type { ClientViewSection } from "@/lib/profile/clientSections";
import type { Language } from "@/lib/i18n";

export type SectionProps = {
  profile: ClientLawyerProfile;
  shown: ReadonlySet<ClientViewSection>;
  language: Language;
};
