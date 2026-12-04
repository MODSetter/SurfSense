import { defaultRehypePlugins } from "streamdown"

import { embeddedImagesOnly } from "./embedded-images-only"

type RehypePluggable = (typeof defaultRehypePlugins)[string]
type Schema = { protocols?: Record<string, string[]> }

const [sanitize, schema] = defaultRehypePlugins.sanitize as unknown as [
  RehypePluggable,
  Schema,
]
const [harden] = defaultRehypePlugins.harden as unknown as [RehypePluggable]

// The citation panel's untrusted pass, plus `data:` on `src` so an image the
// file carries survives sanitize. Harden still refuses any non-image `data:`.
export const SOURCE_REHYPE_PLUGINS = [
  defaultRehypePlugins.raw,
  [
    sanitize,
    {
      ...schema,
      protocols: {
        ...schema.protocols,
        src: [...(schema.protocols?.src ?? []), "data"],
      },
    },
  ],
  embeddedImagesOnly,
  [
    harden,
    {
      allowedLinkPrefixes: ["*"],
      allowedImagePrefixes: [],
      allowedProtocols: ["http", "https", "mailto"],
      allowDataImages: true,
    },
  ],
] as RehypePluggable[]
