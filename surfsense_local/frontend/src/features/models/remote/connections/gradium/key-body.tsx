import { ExternalLink } from "@/features/about/external-link"
import { intl } from "@/i18n/intl"

import { GRADIUM_STUDIO_URL } from "./api"

/** Where the key and any voice beyond the catalog come from, said where the key is asked for. */
export function GradiumKeyBody() {
  return (
    <>
      {intl.formatMessage({
        id: "models_gradium_key_body",
        defaultMessage:
          "Once connected, Gradium’s voice catalog is offered for your podcasts, and you can add any other voice by its ID from Gradium Studio, where you also create the key.",
      })}{" "}
      <ExternalLink href={GRADIUM_STUDIO_URL}>
        {intl.formatMessage({
          id: "models_gradium_studio_link",
          defaultMessage: "Open Gradium Studio",
        })}
      </ExternalLink>
    </>
  )
}
