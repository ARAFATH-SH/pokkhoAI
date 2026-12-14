"use client";

import { useState } from "react";
import {
  LIST_SPECS,
  blankEntry,
  cleanEntry,
  entryProblems,
  isEmptyEntry,
  type FieldSpec,
  type ListName,
} from "@/lib/profile/entrySpecs";

type Row = { id: string; values: Record<string, string> };

export type RepeatableCopy = { add: string; remove: string; empty: string; problem: string; maxReached: string };

const MAX_YEAR = new Date().getFullYear() + 1;

function FieldInput({
  spec,
  label,
  value,
  invalid,
  optionLabels,
  onChange,
}: {
  spec: FieldSpec;
  label: string;
  value: string;
  invalid: boolean;
  optionLabels: Record<string, string>;
  onChange: (value: string) => void;
}) {
  const common = {
    "data-field": spec.name,
    "aria-invalid": invalid || undefined,
    value,
    required: spec.required,
  };
  const control =
    spec.kind === "select" ? (
      <select {...common} onChange={(event) => onChange(event.target.value)}>
        {(spec.options ?? []).map((option) => (
          <option key={option} value={option}>{optionLabels[option] ?? option}</option>
        ))}
      </select>
    ) : spec.kind === "textarea" ? (
      <textarea {...common} rows={2} maxLength={spec.max} onChange={(event) => onChange(event.target.value)} />
    ) : (
      <input
        {...common}
        type={spec.kind === "year" ? "number" : spec.kind === "text" ? "text" : spec.kind}
        inputMode={spec.kind === "year" ? "numeric" : undefined}
        min={spec.kind === "year" ? 1940 : undefined}
        max={spec.kind === "year" ? MAX_YEAR : undefined}
        step={spec.kind === "year" ? 1 : undefined}
        maxLength={spec.max}
        placeholder={spec.kind === "url" ? "https://" : undefined}
        onChange={(event) => onChange(event.target.value)}
      />
    );
  return (
    <label className={spec.kind === "textarea" ? "block wide" : "block"}>
      <span className="field-label">{label}</span>
      {control}
    </label>
  );
}

/**
 * Editor for one repeatable profile list (education, experience, ...). The
 * rows are submitted as JSON in a hidden field; the server action parses and
 * validates them and the list replaces the stored one.
 */
export function RepeatableEntries({
  name,
  initial,
  legend,
  hint,
  labels,
  optionLabels,
  copy,
}: {
  name: ListName;
  initial: Record<string, string>[];
  legend: string;
  hint?: string;
  labels: Record<string, string>;
  optionLabels: Record<string, Record<string, string>>;
  copy: RepeatableCopy;
}) {
  const [rows, setRows] = useState<Row[]>(() => initial.map((values, index) => ({ id: `row-${index}`, values })));
  const [nextId, setNextId] = useState(initial.length);
  const spec = LIST_SPECS[name];
  const fields: readonly FieldSpec[] = spec.fields;
  const full = rows.length >= spec.maxItems;

  const update = (id: string, field: string, value: string) =>
    setRows((current) =>
      current.map((row) => (row.id === id ? { ...row, values: { ...row.values, [field]: value } } : row)),
    );
  const add = () => {
    setRows((current) => [...current, { id: `row-${nextId}`, values: blankEntry(name) }]);
    setNextId((id) => id + 1);
  };
  const remove = (id: string) => setRows((current) => current.filter((row) => row.id !== id));

  return (
    <fieldset className="entries">
      <legend className="profile-subhead">{legend}</legend>
      {hint ? <p className="field-hint">{hint}</p> : null}
      <input type="hidden" name={name} value={JSON.stringify(rows.map((row) => row.values))} />
      {rows.length === 0 ? <p className="entries-empty">{copy.empty}</p> : null}
      {rows.map((row) => {
        const entry = cleanEntry(name, row.values);
        const problems = isEmptyEntry(name, entry) ? [] : entryProblems(name, entry);
        return (
          <div className="entry-row" key={row.id}>
            <div className="edit-case-grid">
              {fields
                .filter((field) => !field.when || row.values[field.when.field] === field.when.value)
                .map((field) => (
                  <FieldInput
                    key={field.name}
                    spec={field}
                    label={labels[field.name] ?? field.name}
                    value={row.values[field.name] ?? ""}
                    invalid={problems.includes(field.name)}
                    optionLabels={optionLabels[field.name] ?? {}}
                    onChange={(value) => update(row.id, field.name, value)}
                  />
                ))}
            </div>
            <div className="entry-row-foot">
              {problems.length > 0 ? <span className="field-hint entry-problem">{copy.problem}</span> : <span />}
              <button className="ghost-button small" type="button" onClick={() => remove(row.id)}>
                {copy.remove}
              </button>
            </div>
          </div>
        );
      })}
      <div className="entries-actions">
        <button className="outline-button small" type="button" onClick={add} disabled={full}>
          + {copy.add}
        </button>
        {full ? <span className="field-hint">{copy.maxReached}</span> : null}
      </div>
    </fieldset>
  );
}
