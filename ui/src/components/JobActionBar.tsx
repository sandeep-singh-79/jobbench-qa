import React from "react";
import { JobRecord } from "../api";
import { JobAutocomplete } from "./JobAutocomplete";

interface JobActionBarProps {
  jobs: JobRecord[];
  selectedJobId: number | null;
  onSelectJobId: (id: number) => void;
  placeholder?: string;
  modeToggle?: React.ReactNode;
  leftExtra?: React.ReactNode;
  children?: React.ReactNode;
}

export const JobActionBar: React.FC<JobActionBarProps> = ({
  jobs,
  selectedJobId,
  onSelectJobId,
  placeholder,
  modeToggle,
  leftExtra,
  children,
}) => (
  <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800 bg-slate-900/60 p-4">
    <div className="flex flex-wrap flex-1 items-center gap-3">
      {modeToggle}
      <JobAutocomplete
        jobs={jobs}
        selectedJobId={selectedJobId}
        onSelectJobId={onSelectJobId}
        placeholder={placeholder}
      />
      {leftExtra}
    </div>
    {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
  </div>
);
