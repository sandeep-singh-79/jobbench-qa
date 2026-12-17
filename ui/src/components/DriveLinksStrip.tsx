import React from "react";
import { ExternalLink } from "lucide-react";
import { JobRecord } from "../api";

interface DriveLinksStripProps {
  job?: JobRecord | null;
  compact?: boolean;
}

export const DriveLinksStrip: React.FC<DriveLinksStripProps> = ({ job, compact = false }) => {
  if (!job?.drive_folder_url) return null;

  if (compact) {
    return (
      <a
        href={job.drive_folder_url}
        target="_blank"
        rel="noreferrer"
        className="inline-flex items-center gap-1 text-sky-400 underline"
      >
        Open Drive Folder <ExternalLink className="h-3 w-3" />
      </a>
    );
  }

  return (
    <div className="rounded-xl border border-sky-800/50 bg-sky-950/30 p-3 text-xs text-sky-200 flex flex-wrap items-center gap-4">
      <span>
        Drive Folder:{" "}
        <a href={job.drive_folder_url} target="_blank" rel="noreferrer" className="underline font-medium">
          job_applications folder <ExternalLink className="inline h-3 w-3" />
        </a>
      </span>
      {job.drive_cv_url && (
        <a href={job.drive_cv_url} target="_blank" rel="noreferrer" className="underline">
          CV on Drive <ExternalLink className="inline h-3 w-3" />
        </a>
      )}
      {job.drive_cl_url && (
        <a href={job.drive_cl_url} target="_blank" rel="noreferrer" className="underline">
          Cover Letter on Drive <ExternalLink className="inline h-3 w-3" />
        </a>
      )}
    </div>
  );
};
