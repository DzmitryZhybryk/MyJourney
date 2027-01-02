import { describe, expect, it } from "vitest";

import enLanding from "../locales/en/landing.json";
import { renderWithProviders, screen, within } from "../test/render";
import { LandingPage } from "./LandingPage";

describe("LandingPage", () => {
  it("рендерит ровно один заголовок первого уровня", () => {
    renderWithProviders(<LandingPage />);

    // A structural page invariant: there is one h1, otherwise heading navigation breaks.
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
  });

  it("ведёт обе точки входа: на регистрацию и на вход", () => {
    renderWithProviders(<LandingPage />);

    const signup = screen.getAllByRole("link", { name: /start your map/iu });
    const login = screen.getAllByRole("link", { name: /log in/iu });

    expect(signup.length).toBeGreaterThan(0);
    expect(login.length).toBeGreaterThan(0);
    expect(signup[0]).toHaveAttribute("href", "/signup");
    expect(login[0]).toHaveAttribute("href", "/login");
  });

  it("разворачивает списки из i18n: фичи, шаги, статистика", () => {
    renderWithProviders(<LandingPage />);

    // The three collections arrive as arrays from translations: check they reached the DOM and did
    // not collapse into nothing (which is how a broken key would fail without the guard).
    expect(screen.getAllByRole("article")).toHaveLength(enLanding.features.items.length);
    expect(screen.getAllByRole("listitem")).toHaveLength(enLanding.steps.items.length);
    for (const { label } of enLanding.atlas.stats) {
      expect(screen.getByText(label)).toBeInTheDocument();
    }
  });

  it("шаги размечены упорядоченным списком, а не набором div", () => {
    renderWithProviders(<LandingPage />);

    // "How it works" is a sequence, and its order must be visible to assistive technologies, not
    // only to the eye. The `list` role is the same for `ul`, hence the tag.
    expect(screen.getByRole("list").tagName).toBe("OL");
  });

  it("цитата подана как blockquote с подписью", () => {
    renderWithProviders(<LandingPage />);

    const figure = within(screen.getByRole("figure"));
    expect(figure.getByRole("blockquote")).toHaveTextContent(enLanding.atlas.journalQuote);
    expect(figure.getByText(enLanding.atlas.journalDate).tagName).toBe("FIGCAPTION");
  });
});
