import { useMemo } from "react"
import { Streamdown } from "streamdown"

import {
  STREAMDOWN_LINK_SAFETY,
  streamdownPlugins,
} from "@/features/studio/viewers/streamdown-config"

import { splitFrontMatter } from "./front-matter"
import { SOURCE_CONTROLS } from "./source-controls"
import { FrontMatterBlock } from "./front-matter-block"
import { SOURCE_REHYPE_PLUGINS } from "./source-rehype-plugins"

/** Markdown a user brought (a file, a note, a notebook cell), rendered read-only.
 *  Its text is untrusted: no request leaves, raw HTML is sanitized. */
export function SourceMarkdown({ markdown }: { markdown: string }) {
  const { frontMatter, body } = useMemo(
    () => splitFrontMatter(markdown),
    [markdown]
  )
  return (
    <div className="text-sm leading-7 wrap-anywhere *:first:mt-0">
      {frontMatter ? <FrontMatterBlock entries={frontMatter} /> : null}
      <Streamdown
        mode="static"
        controls={SOURCE_CONTROLS}
        plugins={streamdownPlugins}
        rehypePlugins={SOURCE_REHYPE_PLUGINS}
        linkSafety={STREAMDOWN_LINK_SAFETY}
      >
        {body}
      </Streamdown>
    </div>
  )
}
