import { describe, expect, it } from "vitest";

import { makeClaims } from "../test/handlers";
import { makeAuthValue, renderRoutes, screen } from "../test/render";
import { AdminRoute } from "./AdminRoute";

describe("AdminRoute", () => {
  it("администратор видит содержимое админки", async () => {
    renderRoutes({
      element: <AdminRoute>admin-content</AdminRoute>,
      path: "/admin",
      authValue: makeAuthValue({ isAuthenticated: true, claims: makeClaims({ role: "admin" }) }),
    });

    expect(await screen.findByText("admin-content")).toBeInTheDocument();
  });

  it("обычного пользователя уводит на главную", async () => {
    renderRoutes({
      element: <AdminRoute>admin-content</AdminRoute>,
      path: "/admin",
      landings: [{ path: "/home", label: "home-landing" }],
      authValue: makeAuthValue({ isAuthenticated: true, claims: makeClaims({ role: "user" }) }),
    });

    expect(await screen.findByText("home-landing")).toBeInTheDocument();
    expect(screen.queryByText("admin-content")).toBeNull();
  });

  it("пока сессия восстанавливается, никуда не уводит: роль ещё неизвестна", () => {
    renderRoutes({
      element: <AdminRoute>admin-content</AdminRoute>,
      path: "/admin",
      landings: [
        { path: "/home", label: "home-landing" },
        { path: "/login", label: "login-landing" },
      ],
      authValue: makeAuthValue({ isBootstrapping: true }),
    });

    expect(screen.queryByText("home-landing")).toBeNull();
    expect(screen.queryByText("login-landing")).toBeNull();
    expect(screen.queryByText("admin-content")).toBeNull();
  });
});
