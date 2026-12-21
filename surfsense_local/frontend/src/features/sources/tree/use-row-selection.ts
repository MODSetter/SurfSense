import { useEffect, useRef, type KeyboardEvent, type MouseEvent } from "react"

import type { TreeRow } from "./visible-rows"

export const NO_ROWS: ReadonlySet<string> = new Set()

// A click on one of these is the control's own, except a row's title.
const ROW_CONTROL = 'button, input, [role="checkbox"], [role="menuitem"]'

function between(rows: TreeRow[], from: string, to: string) {
  const start = rows.findIndex((row) => row.key === from)
  const end = rows.findIndex((row) => row.key === to)
  if (start === -1 || end === -1) return [to]
  const [low, high] = start <= end ? [start, end] : [end, start]
  return rows.slice(low, high + 1).map((row) => row.key)
}

/**
 * Rows picked to move together, apart from the ticks that scope chat: Ctrl or
 * Cmd click toggles a row, Shift click and Shift+arrows take a range, Ctrl+A
 * takes every visible row, Escape clears. Only visible rows stay picked, so a
 * move never carries a row the user can no longer see.
 */
export function useRowSelection({
  rows,
  selected,
  onChange,
  enabled,
}: {
  rows: TreeRow[]
  selected: ReadonlySet<string>
  onChange: (next: ReadonlySet<string>) => void
  enabled: boolean
}) {
  // Where a Shift range starts: the last row clicked or reached by keyboard.
  const anchor = useRef<string | null>(null)

  useEffect(() => {
    if (selected.size === 0) return
    const shown = new Set(rows.map((row) => row.key))
    const kept = [...selected].filter((key) => shown.has(key))
    if (kept.length !== selected.size) onChange(new Set(kept))
  }, [rows, selected, onChange])

  const clicked = (event: MouseEvent<HTMLLIElement>, key: string) => {
    if (!enabled) return
    const target = event.target as Element
    // React carries a click in a row's menu, which is portalled, to the row.
    if (!event.currentTarget.contains(target)) return
    const control = target.closest(ROW_CONTROL)
    if (control && !control.hasAttribute("data-row-title")) return
    const toggles = event.ctrlKey || event.metaKey
    if (event.shiftKey) {
      event.preventDefault()
      event.stopPropagation()
      // With nothing clicked yet, the range is this row alone.
      anchor.current ??= key
      const range = between(rows, anchor.current, key)
      onChange(new Set(toggles ? [...selected, ...range] : range))
    } else if (toggles) {
      event.preventDefault()
      event.stopPropagation()
      const next = new Set(selected)
      if (!next.delete(key)) next.add(key)
      anchor.current = key
      onChange(next)
    } else {
      anchor.current = key
      if (selected.size > 0) onChange(NO_ROWS)
    }
  }

  /** Handles a selection key on the row at `at`; returns the row to focus, if any. */
  const keyed = (
    event: KeyboardEvent<HTMLLIElement>,
    at: number
  ): { handled: boolean; focus?: TreeRow } => {
    if (!enabled) return { handled: false }
    const row = rows[at]
    if (
      event.shiftKey &&
      (event.key === "ArrowDown" || event.key === "ArrowUp")
    ) {
      const next = rows[event.key === "ArrowDown" ? at + 1 : at - 1]
      if (!next) return { handled: true }
      anchor.current ??= row.key
      onChange(new Set(between(rows, anchor.current, next.key)))
      return { handled: true, focus: next }
    }
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "a") {
      onChange(new Set(rows.map((candidate) => candidate.key)))
      return { handled: true }
    }
    if (event.key === "Escape" && selected.size > 0) {
      onChange(NO_ROWS)
      return { handled: true }
    }
    return { handled: false }
  }

  // Focus moved without Shift: a later range starts here.
  const reached = (key: string) => {
    anchor.current = key
  }

  return { clicked, keyed, reached }
}
