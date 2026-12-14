import Link from "next/link";
import { Icon } from "@/components/Icon";
import type { PriorityDashboard, PriorityFilters } from "@/lib/api/priorities";
import type { Language } from "@/lib/i18n";
import { prioritiesCopy } from "@/lib/prioritiesCopy";

/** A plain GET form: filters live in the URL, the server applies them (no client script needed). */
export function PriorityFiltersBar({ options, current, month, language }: {
  options: PriorityDashboard["filters"]; current: PriorityFilters; month: string; language: Language;
}) {
  const copy = prioritiesCopy[language];
  return (
    <form className="panel priority-filters" method="get" action="/lawyer/today" aria-label={copy.filters}>
      <input type="hidden" name="month" value={month} />
      <label className="search-box">
        <Icon name="search" size={18} />
        <input name="q" defaultValue={current.q ?? ""} placeholder={copy.search} aria-label={copy.search} maxLength={200} />
      </label>
      <select name="court" defaultValue={current.court ?? ""} aria-label={copy.allCourts}>
        <option value="">{copy.allCourts}</option>
        {options.courts.map((court) => <option key={court} value={court}>{court}</option>)}
      </select>
      <select name="caseType" defaultValue={current.caseType ?? ""} aria-label={copy.allTypes}>
        <option value="">{copy.allTypes}</option>
        {options.case_types.map((type) => <option key={type} value={type}>{type}</option>)}
      </select>
      <select name="clientId" defaultValue={current.clientId ?? ""} aria-label={copy.allClients}>
        <option value="">{copy.allClients}</option>
        {options.clients.map((client) => <option key={client.id} value={client.id}>{client.name}</option>)}
      </select>
      <label className="urgent-toggle">
        <input type="checkbox" name="urgent" value="1" defaultChecked={current.urgent} />
        {copy.urgentOnly}
      </label>
      <button type="submit" className="outline-button">{copy.apply}</button>
      <Link className="text-link" href={`/lawyer/today?month=${encodeURIComponent(month)}`}>{copy.clear}</Link>
    </form>
  );
}
