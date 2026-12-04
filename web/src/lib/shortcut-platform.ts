export type ShortcutPlatform = "mac" | "windows" | "other";

export function readShortcutPlatform(): ShortcutPlatform {
  if (typeof navigator === "undefined") return "other";
  const browser = navigator as Navigator & { userAgentData?: { platform?: string } };
  const platform = browser.userAgentData?.platform || browser.platform;
  if (/^mac/i.test(platform)) return "mac";
  return /^win/i.test(platform) ? "windows" : "other";
}
