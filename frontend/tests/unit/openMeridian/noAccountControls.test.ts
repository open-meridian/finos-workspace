import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import { describe, expect, it } from "vitest";

// The deployment admin manages access and sign-in, in the dashboard: the
// Workspace's own front end offers no 2FA, account deletion or log out.
// The admin area (routes/admin) is upstream's, and the plugin's build leaves
// it out whole (VITE_OPEN_MERIDIAN, main.tsx).
const SRC = resolve(__dirname, "../../../src");
const ADMIN = join(SRC, "routes", "admin");

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (path === ADMIN) return [];
    if (statSync(path).isDirectory()) return sources(path);
    return /\.(tsx?|json)$/.test(name) ? [path] : [];
  });
}

const OFFERED = [
  "Two-Factor Authentication",
  "Enable 2FA",
  "Delete Account",
  "Log out",
  "login again",
];

describe("no account, sign-in or 2FA controls", () => {
  const files = sources(SRC).map((path) => ({
    path: path.slice(SRC.length + 1),
    text: readFileSync(path, "utf8"),
  }));

  it.each(OFFERED)("no screen offers %s", (words) => {
    expect(files.filter((f) => f.text.includes(words)).map((f) => f.path)).toEqual([]);
  });

  it("Settings has no Security tab", () => {
    const settings = files.find((f) => f.path === join("routes", "settings.tsx"));
    expect(settings?.text).toBeDefined();
    expect(settings?.text).not.toMatch(/SecurityTab|id: "security"/);
  });

  it("the menu under the logo has no log out entry", () => {
    const menu = files.find(
      (f) => f.path === join("components", "LayoutAuth", "HamburgerMenu.tsx"),
    );
    expect(menu?.text).toBeDefined();
    expect(menu?.text).not.toMatch(/id: "logout"|logout: true/);
  });
});
