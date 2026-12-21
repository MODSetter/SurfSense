import type { MoveTarget } from "./move-to-dialog"
import { TOP, chainOf, type SourceIndex } from "./source-index"
import { documentKey, folderKey } from "./visible-rows"

/** A row's key in the selection, for a dragged or menu-picked row. */
export const keyOfTarget = (target: {
  kind: "folder" | "document"
  id: number
}) => (target.kind === "folder" ? folderKey(target.id) : documentKey(target.id))

/**
 * The selected rows as moves, in selection order. A row inside a selected
 * folder is left out: it moves with that folder and stays where it is in it.
 */
export function selectionTargets(
  index: SourceIndex,
  selected: Iterable<string>
): MoveTarget[] {
  const folders = new Set<number>()
  const order: { kind: "folder" | "document"; id: number }[] = []
  for (const key of selected) {
    const [kind, raw] = key.split(":")
    const id = Number(raw)
    if (kind === "folder" && index.folders.has(id)) {
      folders.add(id)
      order.push({ kind, id })
    } else if (kind === "document" && index.folderOfDocument.has(id)) {
      order.push({ kind, id })
    }
  }
  const insideSelected = (folder: number | typeof TOP) =>
    chainOf(index, folder).some((ancestor) => folders.has(ancestor))

  return order.flatMap((item): MoveTarget[] => {
    if (item.kind === "folder") {
      const parent = index.parentOf.get(item.id) ?? TOP
      if (insideSelected(parent)) return []
      const folder = index.folders.get(item.id)
      return [
        { kind: "folder", id: item.id, name: folder?.name ?? "", from: parent },
      ]
    }
    const from = index.folderOfDocument.get(item.id) ?? TOP
    if (insideSelected(from)) return []
    const document = index.childDocuments
      .get(from)
      ?.find((candidate) => candidate.id === item.id)
    return [
      { kind: "document", id: item.id, name: document?.title ?? "", from },
    ]
  })
}
