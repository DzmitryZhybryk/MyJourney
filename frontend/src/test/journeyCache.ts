import type { QueryClient, QueryKey } from "@tanstack/react-query";

import { getJourneysGlobeQueryKey, getJourneysMapQueryKey } from "../api/sdk";
import { movementsQueryOptions } from "../pages/journeys/movements/movementsQuery";

/**
 * Fills the cache as if the map, the globe and the movements map (unfiltered and with one transport
 * type) had been visited, and returns their keys. With nothing mounted on them an invalidation only
 * marks them stale, so a test reads `isInvalidated`.
 */
export function seedJourneyMaps(queryClient: QueryClient): readonly QueryKey[] {
  const noMovements = { firstYear: null, lastYear: null, connections: [] };
  const mapKey = getJourneysMapQueryKey();
  const globeKey = getJourneysGlobeQueryKey();
  const movementsKey = movementsQueryOptions().queryKey;
  const filteredMovementsKey = movementsQueryOptions(["air"]).queryKey;
  queryClient.setQueryData(mapKey, { countries: [] });
  queryClient.setQueryData(globeKey, { cities: [] });
  queryClient.setQueryData(movementsKey, noMovements);
  queryClient.setQueryData(filteredMovementsKey, noMovements);
  return [mapKey, globeKey, movementsKey, filteredMovementsKey];
}
