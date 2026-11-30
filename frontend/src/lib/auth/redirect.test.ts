import { describe, expect, it } from "vitest";
import { loginUrlFor, safeNextPath } from "./redirect";

describe("safeNextPath", () => {
  it.each([
    ["/share/abc123", "/share/abc123"],
    ["/manuscript/42?tab=translation", "/manuscript/42?tab=translation"],
    ["/profile#username", "/profile#username"],
    ["/", "/"],
  ])("keeps the app path %s", (next, expected) => {
    expect(safeNextPath(next)).toBe(expected);
  });

  it.each([
    ["//evil.com", "starts with two slashes"],
    ["/\t/evil.com", "a tab before the second slash (the browser removes it)"],
    ["/\n/evil.com", "a new line before the second slash"],
    ["\t//evil.com", "a tab at the start"],
    ["/\\evil.com", "a backslash, which the browser reads as a slash"],
    ["https://evil.com/share/abc", "a full URL"],
    ["javascript:alert(1)", "a script address"],
    ["http://[", "an invalid address"],
  ])("refuses %j (%s)", (next) => {
    expect(safeNextPath(next)).toBe("/");
  });

  it.each([null, undefined, ""])("falls back to / for %j", (next) => {
    expect(safeNextPath(next)).toBe("/");
  });
});

describe("loginUrlFor", () => {
  it("adds the page as ?next=", () => {
    expect(loginUrlFor("/share/abc123")).toBe("/auth?next=%2Fshare%2Fabc123");
  });

  it("leaves out ?next= for the library", () => {
    expect(loginUrlFor("/")).toBe("/auth");
  });

  it("gives a path that safeNextPath accepts again", () => {
    const next = new URLSearchParams(loginUrlFor("/share/abc?x=1").split("?")[1]).get("next");
    expect(safeNextPath(next)).toBe("/share/abc?x=1");
  });
});
