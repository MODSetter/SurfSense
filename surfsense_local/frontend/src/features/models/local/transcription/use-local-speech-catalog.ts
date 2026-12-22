import { useLocalCatalog } from "../catalog/use-local-catalog"
import { localSpeechModels } from "./api"

export function useLocalSpeechCatalog() {
  return useLocalCatalog(localSpeechModels)
}
