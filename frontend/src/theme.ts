const themeKey = "assessment-studio.theme";

export type Theme = "assessment-light" | "assessment-dark";

export function initialTheme(): Theme {
  try {
    const savedTheme = localStorage.getItem(themeKey);
    if (savedTheme === "assessment-light" || savedTheme === "assessment-dark") return savedTheme;
  } catch {
    // Storage can be blocked by browser policy.
  }
  return matchMedia("(prefers-color-scheme: dark)").matches ? "assessment-dark" : "assessment-light";
}

export function applyTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
  try {
    localStorage.setItem(themeKey, theme);
  } catch {
    // The setting still applies for this page.
  }
}
