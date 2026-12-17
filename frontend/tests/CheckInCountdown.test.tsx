import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { CheckInCountdown } from "../src/components/CheckInCountdown";

describe("CheckInCountdown", () => {
  it("displays remaining countdown from server UTC deadline", () => {
    const now = Date.parse("2026-12-17T18:00:00Z");
    render(
      <CheckInCountdown
        dueAtIso="2026-12-17T18:10:05Z"
        status="ACTIVE"
        currentCheckIn={{
          checkin_id: "chk-1",
          sequence: 1,
          status: "PENDING",
          due_at: "2026-12-17T18:10:05Z",
          reminder_at: "2026-12-17T18:08:05Z",
          confirmed_at: null,
        }}
        nowMsOverride={now}
      />,
    );

    expect(screen.getByText(/Next check-in #1 due in 10:05/i)).toBeInTheDocument();
  });

  it("displays overdue status when deadline has passed", () => {
    const now = Date.parse("2026-12-17T18:12:30Z");
    render(
      <CheckInCountdown
        dueAtIso="2026-12-17T18:10:00Z"
        status="OVERDUE"
        currentCheckIn={{
          checkin_id: "chk-1",
          sequence: 1,
          status: "MISSED",
          due_at: "2026-12-17T18:10:00Z",
          reminder_at: "2026-12-17T18:08:00Z",
          confirmed_at: null,
        }}
        nowMsOverride={now}
      />,
    );

    expect(screen.getByText(/Check-in #1 overdue by 02:30/i)).toBeInTheDocument();
  });
});
