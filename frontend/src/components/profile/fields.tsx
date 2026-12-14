import type { HTMLInputTypeAttribute, ReactNode } from "react";

/* Small form building blocks for the profile tabs (server components, plain inputs). */

export function TextInput({
  name,
  label,
  value,
  max,
  hint,
  type = "text",
  wide = false,
  required = false,
  disabled = false,
  extra,
}: {
  name: string;
  label: string;
  value: string | number | null | undefined;
  max?: number;
  hint?: string;
  type?: HTMLInputTypeAttribute;
  wide?: boolean;
  required?: boolean;
  disabled?: boolean;
  extra?: { min?: number; max?: number; placeholder?: string; autoComplete?: string; inputMode?: "numeric" | "tel" | "email" };
}) {
  return (
    <label className={wide ? "block wide" : "block"}>
      <span className="field-label">{label}</span>
      <input
        name={disabled ? undefined : name}
        type={type}
        maxLength={max}
        required={required}
        disabled={disabled}
        defaultValue={value ?? ""}
        min={extra?.min}
        max={extra?.max}
        placeholder={extra?.placeholder}
        autoComplete={extra?.autoComplete}
        inputMode={extra?.inputMode}
      />
      {hint ? <span className="field-hint">{hint}</span> : null}
    </label>
  );
}

export function TextArea({
  name,
  label,
  value,
  max,
  hint,
  rows = 4,
  lang,
}: {
  name: string;
  label: string;
  value: string | null | undefined;
  max: number;
  hint?: string;
  rows?: number;
  lang?: "bn" | "en";
}) {
  return (
    <label className="block wide">
      <span className="field-label">{label}</span>
      <textarea name={name} rows={rows} maxLength={max} defaultValue={value ?? ""} lang={lang} />
      {hint ? <span className="field-hint">{hint}</span> : null}
    </label>
  );
}

export function SelectInput<T extends string>({
  name,
  label,
  value,
  options,
  labels,
  emptyLabel,
}: {
  name: string;
  label: string;
  value: T | null | undefined;
  options: readonly T[];
  labels: Record<T, string>;
  /** When given, an empty choice (clears the value). */
  emptyLabel?: string;
}) {
  return (
    <label className="block">
      <span className="field-label">{label}</span>
      <select name={name} defaultValue={value ?? ""}>
        {emptyLabel !== undefined ? <option value="">{emptyLabel}</option> : null}
        {options.map((option) => (
          <option key={option} value={option}>{labels[option]}</option>
        ))}
      </select>
    </label>
  );
}

export function CheckGroup<T extends string>({
  legend,
  hint,
  name,
  options,
  labels,
  checked,
}: {
  legend: string;
  hint?: ReactNode;
  name: string;
  options: readonly T[];
  labels: Record<T, string>;
  checked: readonly string[];
}) {
  return (
    <fieldset className="profile-checks">
      <legend className="field-label">{legend}</legend>
      {hint ? <span className="field-hint">{hint}</span> : null}
      <div>
        {options.map((option) => (
          <label key={option}>
            <input type="checkbox" name={name} value={option} defaultChecked={checked.includes(option)} />
            {labels[option]}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
