import React from "react";

export type BadgeTone = "success" | "warning" | "danger" | "info" | "accent" | "neutral";

const TONE_CLASSES: Record<BadgeTone, string> = {
  success: "bg-emerald-950 text-emerald-300 border border-emerald-800/50",
  warning: "bg-amber-950 text-amber-300 border border-amber-800/50",
  danger: "bg-rose-950 text-rose-300 border border-rose-800/50",
  info: "bg-sky-950 text-sky-300 border border-sky-800/50",
  accent: "bg-purple-950 text-purple-200 border border-purple-800/50",
  neutral: "bg-slate-800 text-slate-300 border border-slate-700/60",
};

interface StatusBadgeProps {
  tone?: BadgeTone;
  label: React.ReactNode;
  className?: string;
}

export const StatusBadge: React.FC<StatusBadgeProps> = ({ tone = "neutral", label, className = "" }) => (
  <span className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-semibold ${TONE_CLASSES[tone]} ${className}`}>
    {label}
  </span>
);
