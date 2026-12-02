import { createRouter, createWebHistory } from "vue-router";
import DashboardView from "./views/DashboardView.vue";
import RoutesView from "./views/RoutesView.vue";

export const routes = [
  { path: "/", name: "routes", component: RoutesView, meta: { title: "Trajets" } },
  {
    path: "/dashboard",
    name: "dashboard",
    component: DashboardView,
    meta: { title: "Tableau de bord" },
  },
];

export const router = createRouter({ history: createWebHistory(), routes });
