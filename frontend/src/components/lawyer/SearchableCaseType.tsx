"use client";

import type { Localized } from "@/lib/api/lawyerTypes";
import { pick, type Language } from "@/lib/i18n";

export function SearchableCaseType({
  caseTypes,
  language,
  placeholder,
}: {
  caseTypes: Localized[];
  language: Language;
  placeholder: string;
}) {
  return (
    <>
      <input
        name="caseType"
        list="case-types"
        required
        placeholder={placeholder}
        autoComplete="off"
      />
      <datalist id="case-types">
        {caseTypes.map((caseType) => (
          <option key={caseType.en} value={pick(caseType, language)}>
            {pick(caseType, language)}
          </option>
        ))}
      </datalist>
    </>
  );
}
