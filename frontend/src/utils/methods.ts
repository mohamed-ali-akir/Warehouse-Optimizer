import type { MethodName } from "../api/types";

/** Colour follows the method everywhere (same palette as the Python charts). */
export const METHOD_COLORS: Record<MethodName, string> = {
  naive: "#f47230",
  sshape: "#00b894",
  ortools: "#257de0",
};

export const METHOD_SHORT: Record<MethodName, string> = {
  naive: "Naïf",
  sshape: "S-shape",
  ortools: "OR-Tools",
};

export const METHODS: MethodName[] = ["naive", "sshape", "ortools"];
