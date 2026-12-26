import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import { getJourneysMapQueryKey, getJourneyYearsQueryKey } from "../../api/sdk";
import { pickCity, pickOption, renderAddJourney, submitMoscowToLondon } from "../../test/addJourney";
import { GEO_CITIES, server } from "../../test/handlers";
import { seedJourneyMaps } from "../../test/journeyCache";
import { createTestQueryClient, screen } from "../../test/render";
import { feedQueryOptions, NO_FEED_FILTERS } from "./all/feedQuery";

// Form scenarios are split across files (*.errors / *.validation / *.fields / *.scene): every
// city pick waits for the autocomplete debounce, and in one file they would run strictly in sequence.

const [MOSCOW, LONDON] = GEO_CITIES;

describe("AddJourneyPage — отправка", () => {
  it("создаёт поездку с id выбранных городов и ведёт в список поездок", async () => {
    let body: unknown = null;
    server.use(
      http.post("/v1/journeys/", async ({ request }) => {
        body = await request.json();
        return new HttpResponse(null, { status: 201 });
      }),
    );
    const { user } = renderAddJourney();

    await submitMoscowToLondon(user);

    expect(await screen.findByText("journeys-landing")).toBeInTheDocument();
    expect(body).toEqual({
      originCityId: MOSCOW.cityId,
      destinationCityId: LONDON.cityId,
      transportType: "air",
      traveledYear: 2020,
    });
  });

  it("успешное создание помечает устаревшими карты, глобус, годы и ленту при любых фильтрах", async () => {
    const queryClient = createTestQueryClient();
    const yearsKey = getJourneyYearsQueryKey();
    const feedKey = feedQueryOptions(NO_FEED_FILTERS).queryKey;
    const filteredFeedKey = feedQueryOptions({ ...NO_FEED_FILTERS, transportTypes: ["air"] }).queryKey;
    const emptyFeed = { pages: [{ items: [], nextCursor: null }], pageParams: [{}] };
    queryClient.setQueryData(yearsKey, { years: [] });
    queryClient.setQueryData(feedKey, emptyFeed);
    queryClient.setQueryData(filteredFeedKey, emptyFeed);
    const cachedKeys = [...seedJourneyMaps(queryClient), yearsKey, feedKey, filteredFeedKey];
    const { user } = renderAddJourney(queryClient);

    await submitMoscowToLondon(user);

    expect(await screen.findByText("journeys-landing")).toBeInTheDocument();
    expect(cachedKeys.filter((key) => !queryClient.getQueryState(key)?.isInvalidated)).toEqual([]);
  });

  it("провал создания карту не трогает — инвалидировать нечего", async () => {
    server.use(http.post("/v1/journeys/", () => HttpResponse.error()));
    const queryClient = createTestQueryClient();
    queryClient.setQueryData(getJourneysMapQueryKey(), { countries: [] });
    const { user } = renderAddJourney(queryClient);

    await submitMoscowToLondon(user);

    expect(await screen.findByText("Network error. Please try again.")).toBeInTheDocument();
    expect(queryClient.getQueryState(getJourneysMapQueryKey())?.isInvalidated).toBe(false);
  });

  it("кнопка swap меняет «откуда»/«куда» местами — в полях и в payload", async () => {
    let body: unknown = null;
    server.use(
      http.post("/v1/journeys/", async ({ request }) => {
        body = await request.json();
        return new HttpResponse(null, { status: 201 });
      }),
    );
    const { user } = renderAddJourney();

    await pickCity({ user, label: "From", query: "Mos", option: /Moscow/iu });
    await pickCity({ user, label: "To", query: "Lon", option: /London/iu });

    await user.click(screen.getByRole("button", { name: "Swap origin and destination" }));

    // The visible field text followed the swapped form values.
    expect(screen.getByLabelText("From")).toHaveValue("London");
    expect(screen.getByLabelText("To")).toHaveValue("Moscow");

    await pickOption({ user, trigger: screen.getByPlaceholderText("Choose transport"), option: "Air" });
    await pickOption({ user, trigger: screen.getByPlaceholderText("Select year"), option: "2020" });
    await user.click(screen.getByRole("button", { name: "Add journey" }));

    expect(await screen.findByText("journeys-landing")).toBeInTheDocument();
    expect(body).toMatchObject({ originCityId: LONDON.cityId, destinationCityId: MOSCOW.cityId });
  });
});
