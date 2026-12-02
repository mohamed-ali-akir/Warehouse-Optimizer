import { describe, expect, it } from "vitest";
import { formatDay, formatGain, formatMeters, formatMs, formatNumber, formatPct } from "../format";

const nbsp = (s: string) => s.replace(/\s/g, " ");

describe("format", () => {
  it("formats metres and percentages in French", () => {
    expect(nbsp(formatMeters(1234.4))).toBe("1 234 m");
    expect(nbsp(formatPct(51.59))).toBe("51,6 %");
    expect(formatPct(null)).toBe("—");
    expect(formatPct(Number.NaN)).toBe("—");
  });
  it("formats durations and numbers", () => {
    expect(nbsp(formatMs(0.137))).toBe("0,14 ms");
    expect(nbsp(formatMs(204.2))).toBe("204 ms");
    expect(nbsp(formatNumber(39124))).toBe("39 124");
  });
  it("formats ISO days", () => {
    expect(formatDay("2026-01-05")).toBe("lun. 05/01");
  });
});

describe("formatGain", () => {
  it("shows a reduction with a minus sign and an increase with a plus sign", () => {
    expect(nbsp(formatGain(59.19))).toBe("−59,2 %");
    expect(nbsp(formatGain(-8.5))).toBe("+8,5 %");
    expect(nbsp(formatGain(0))).toBe("0,0 %");
    expect(formatGain(null)).toBe("—");
  });
});
