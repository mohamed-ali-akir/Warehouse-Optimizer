import { ref } from "vue";
import {
  BarElement,
  CategoryScale,
  Chart,
  Filler,
  Legend,
  LinearScale,
  LineElement,
  PointElement,
  Tooltip,
} from "chart.js";

Chart.register(
  BarElement,
  CategoryScale,
  Filler,
  Legend,
  LinearScale,
  LineElement,
  PointElement,
  Tooltip,
);
Chart.defaults.locale = "fr-FR";
Chart.defaults.font.family = 'Inter, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif';

/** Bumped when the OS colour scheme changes, so that chart computeds re-run. */
export const themeVersion = ref(0);
if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
  window
    .matchMedia("(prefers-color-scheme: dark)")
    .addEventListener("change", () => themeVersion.value++);
}

/** Colours read from CSS tokens so that charts follow light / dark mode (reactive). */
export function themeColors(): { text: string; muted: string; grid: string } {
  void themeVersion.value; // reactive dependency
  const style = getComputedStyle(document.documentElement);
  const get = (name: string, fallback: string) => style.getPropertyValue(name).trim() || fallback;
  return {
    text: get("--text-primary", "#191919"),
    muted: get("--text-secondary", "#666666"),
    grid: get("--grid", "#e6e6e6"),
  };
}
