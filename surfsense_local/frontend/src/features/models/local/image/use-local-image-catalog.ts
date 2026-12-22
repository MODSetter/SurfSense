import { useCallback } from "react"

import { useLocalCatalog } from "../catalog/use-local-catalog"
import type { ModelCatalog } from "../chat/api"
import { localImageRows, type SdCppSlot } from "./api"

export function useLocalImageCatalog(slot: SdCppSlot = "image_gen") {
  const select = useCallback(
    (catalog: ModelCatalog) => localImageRows(catalog, slot),
    [slot]
  )
  return useLocalCatalog(select)
}
