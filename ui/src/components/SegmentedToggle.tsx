import React from "react";

export interface ToggleOption<T extends string> {
  value: T;
  label: string;
  badge?: string | number;
}

interface SegmentedToggleProps<T extends string> {
  options: ToggleOption<T>[];
  value: T;
  onChange: (value: T) => void;
  disabled?: boolean;
}

export function SegmentedToggle<T extends string>({
  options,
  value,
  onChange,
  disabled = false,
}: SegmentedToggleProps<T>) {
  return (
    <div className="inline-flex rounded-lg border border-slate-700 bg-slate-950 p-0.5 text-xs">
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            disabled={disabled}
            onClick={() => onChange(opt.value)}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1 font-medium transition disabled:opacity-50 ${
              active ? "bg-indigo-600 text-white" : "text-slate-400 hover:text-white"
            }`}
          >
            <span>{opt.label}</span>
            {opt.badge !== undefined && (
              <span
                className={`rounded-full px-1.5 py-0.5 text-[10px] ${
                  active ? "bg-indigo-500/40 text-indigo-100" : "bg-slate-800 text-slate-300"
                }`}
              >
                {opt.badge}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
