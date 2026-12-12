import type { ComponentType } from "react"

import { MarkdownViewer } from "./markdown-viewer"
import { PdfViewer } from "./pdf-viewer"

export type FileViewerProps = {
  url: string
  mimeType: string
  sizeBytes: number | null
  title: string
  actionsContainer: HTMLElement | null
  /** Hands the file to the OS app, or downloads it in Docker. */
  onOpen: () => void
}

const FILE_VIEWERS: Record<string, ComponentType<FileViewerProps>> = {
  "application/pdf": PdfViewer,
  "text/markdown": MarkdownViewer,
}

export function getFileViewer(
  mimeType: string | null
): ComponentType<FileViewerProps> | null {
  return mimeType ? (FILE_VIEWERS[mimeType] ?? null) : null
}
