import { useLocalCatalog } from "../catalog/use-local-catalog"
import { localAudioCatalog } from "./api"

export function useLocalAudioCatalog() {
  return useLocalCatalog(localAudioCatalog)
}
