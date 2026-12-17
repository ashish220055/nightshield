import type { JourneyStatus } from "../types/api";

function statusBadgeClass(status: JourneyStatus): string {
  if (status === "SAFE" || status === "ACTIVE") return "ns-badge ns-badge-ok";
  if (status === "ESCALATING") return "ns-badge ns-badge-danger";
  return "ns-badge ns-badge-warn";
}

export function JourneyStatusBadge({ status }: { status: JourneyStatus }) {
  return <span className={statusBadgeClass(status)}>{status}</span>;
}
