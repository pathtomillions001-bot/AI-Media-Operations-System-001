import { afterEach, describe, expect, it, vi } from "vitest";

import {
  createDashboardSession,
  dashboardAuthConfigured,
  dashboardAuthRequired,
  isDashboardSessionValid,
  passwordMatches,
} from "@/lib/auth";

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("dashboard session protection", () => {
  it("signs, verifies, expires, and rejects a modified session cookie", () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("DASHBOARD_ACCESS_PASSWORD", "strong-password");
    vi.stubEnv("SESSION_SECRET", "s".repeat(48));
    const now = 1_800_000_000;
    const session = createDashboardSession(now);

    expect(dashboardAuthRequired()).toBe(true);
    expect(dashboardAuthConfigured()).toBe(true);
    expect(isDashboardSessionValid(session, now + 5)).toBe(true);
    expect(isDashboardSessionValid(session, now + 8 * 60 * 60)).toBe(false);
    expect(isDashboardSessionValid(`${session}x`, now + 5)).toBe(false);
    expect(passwordMatches("strong-password")).toBe(true);
    expect(passwordMatches("wrong-password")).toBe(false);
  });

  it("fails closed when production credentials are missing", () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("DASHBOARD_ACCESS_PASSWORD", "");
    vi.stubEnv("SESSION_SECRET", "");

    expect(dashboardAuthRequired()).toBe(true);
    expect(dashboardAuthConfigured()).toBe(false);
    expect(isDashboardSessionValid(undefined)).toBe(false);
  });
});
