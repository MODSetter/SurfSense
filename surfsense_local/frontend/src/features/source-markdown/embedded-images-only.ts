type HtmlNode = {
  type: string
  tagName?: string
  value?: string
  properties?: { alt?: unknown; src?: unknown }
  children?: HtmlNode[]
}

const EMBEDDED_IMAGE = /^data:image\//i

const isBlank = (node: HtmlNode) =>
  node.type === "text" && (node.value ?? "").trim() === ""

function keepEmbeddedImages(parent: HtmlNode) {
  parent.children = parent.children?.flatMap((child): HtmlNode[] => {
    if (child.tagName === "img") {
      if (EMBEDDED_IMAGE.test(String(child.properties?.src ?? ""))) {
        return [child]
      }
      const alt = String(child.properties?.alt ?? "").trim()
      return alt ? [{ type: "text", value: alt }] : []
    }
    keepEmbeddedImages(child)
    const emptied =
      child.tagName === "p" && (child.children ?? []).every(isBlank)
    return emptied ? [] : [child]
  })
}

/** A rehype pass: an image carried in the file as a `data:image/` URI shows;
 *  any other reads as its description, so rendering a source fetches nothing. */
export function embeddedImagesOnly() {
  return keepEmbeddedImages
}
