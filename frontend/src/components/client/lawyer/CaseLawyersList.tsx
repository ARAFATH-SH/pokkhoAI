import Link from "next/link";
import { Avatar, caseLawyerPhotoUrl } from "@/components/Avatar";
import { Icon } from "@/components/Icon";
import type { CaseLawyer } from "@/lib/api/clientLawyers";
import { dictionaries, type Language } from "@/lib/i18n";

function profileHref(caseId: string, lawyerId: string) {
  return `/client/cases/${encodeURIComponent(caseId)}/lawyers/${encodeURIComponent(lawyerId)}`;
}

/** The lawyers on the client's case (lead first), each linking to the profile they share. */
export function CaseLawyersList({ caseId, lawyers, language }: { caseId: string; lawyers: CaseLawyer[]; language: Language }) {
  if (lawyers.length === 0) return null;
  const copy = dictionaries[language];
  const view = copy.clientLawyer;
  const sorted = lawyers.toSorted((a, b) => Number(b.case_role === "lead_lawyer") - Number(a.case_role === "lead_lawyer"));
  return (
    <div className="case-lawyers">
      <span className="field-label">{view.teamTitle}</span>
      <ul>
        {sorted.map((lawyer) => (
          <li key={lawyer.lawyer_id}>
            <Link href={profileHref(caseId, lawyer.lawyer_id)} className="case-lawyer-link">
              <Avatar name={lawyer.full_name} src={caseLawyerPhotoUrl(caseId, lawyer.lawyer_id, lawyer.photo_id)} size={36} />
              <span>
                <b>{lawyer.full_name}</b>
                <small>
                  {lawyer.case_role === "lead_lawyer" ? view.leadLawyer : view.teamLawyer}
                  {lawyer.designation && lawyer.designation !== "other"
                    ? ` · ${copy.profileV2.designationOptions[lawyer.designation]}`
                    : null}
                  {lawyer.verified_lawyer ? ` · ${copy.profileV2.verifiedLawyer}` : null}
                </small>
              </span>
              <span className="case-lawyer-cta">
                {view.viewProfile}
                <Icon name="chevron" size={16} />
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
