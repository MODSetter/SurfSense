import { useQuery } from "@tanstack/react-query"

import { MODELS_QUERY_KEY } from "../../models-query"
import { getModelCatalog, type ModelCatalog } from "../chat/api"

export const localCatalogQueryKey = [
  ...MODELS_QUERY_KEY,
  "local",
  "catalog",
] as const

/**
 * This computer's catalog, one request however many slots read it: each slot
 * selects its rows from the same answer rather than asking again.
 */
// No refresh parameter and no rescan: the catalog is the manifest plus a
// directory listing, priced locally, so there is nothing to re-probe.
export function useLocalCatalog<T = ModelCatalog>(
  select?: (catalog: ModelCatalog) => T
) {
  return useQuery({
    queryKey: localCatalogQueryKey,
    queryFn: ({ signal }) => getModelCatalog(signal),
    select,
  })
}
