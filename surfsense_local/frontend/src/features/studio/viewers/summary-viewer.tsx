import { Streamdown } from "streamdown"

import { intl } from "@/i18n/intl"

import type { ArtifactDetail } from "../api"
import {
  STREAMDOWN_LINK_SAFETY,
  streamdownPlugins,
  UNTRUSTED_REHYPE_PLUGINS,
} from "./streamdown-config"
import { VIEWER_PADDING } from "./viewer-layout"

export function SummaryViewer({ artifact }: { artifact: ArtifactDetail }) {
  return (
    <div className={`${VIEWER_PADDING} text-sm leading-7`}>
      {/* mode="static": this content is already fully loaded, not
          streaming token-by-token like a chat reply. Streamdown renders
          complete content immediately either way — naming the mode just
          documents the intent instead of relying on the (also correct)
          default. */}
      <Streamdown
        mode="static"
        plugins={streamdownPlugins}
        // The agent writes this text and reads untrusted pages: no image loads.
        rehypePlugins={UNTRUSTED_REHYPE_PLUGINS}
        linkSafety={STREAMDOWN_LINK_SAFETY}
      >
        {artifact.content ||
          intl.formatMessage({
            id: "studio_summary_viewer_empty",
            defaultMessage: "This artifact has no text body.",
          })}
      </Streamdown>
    </div>
  )
}
