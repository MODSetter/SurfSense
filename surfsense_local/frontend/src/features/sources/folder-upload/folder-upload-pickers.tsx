import {
  useImperativeHandle,
  useRef,
  useState,
  type ChangeEvent,
  type Ref,
} from "react"

import { Input } from "@/components/ui/input"
import { intl } from "@/i18n/intl"

import { SOURCE_FILE_ACCEPT } from "../api"
import type { UploadEntry } from "./upload-plan"

/** What a folder's menu picks: files, or a folder with each file's path under it. */
export type PickKind = "files" | "folder"

export type FolderUploadPicker = {
  pick: (kind: PickKind, into: { id: number; name: string }) => void
}

/**
 * The file pickers behind a folder's Upload items. They sit outside the
 * folder's menu, which unmounts on close before the picker answers.
 */
export function FolderUploadPickers({
  ref,
  disabled,
  onPicked,
}: {
  ref: Ref<FolderUploadPicker>
  disabled: boolean
  onPicked: (entries: UploadEntry[], folderId: number) => void
}) {
  const fileInput = useRef<HTMLInputElement>(null)
  const folderInput = useRef<HTMLInputElement>(null)
  // Named in the inputs' labels, so a screen reader hears where files go.
  const [into, setInto] = useState<{ id: number; name: string } | null>(null)

  useImperativeHandle(
    ref,
    () => ({
      pick: (kind, folder) => {
        setInto(folder)
        ;(kind === "files" ? fileInput : folderInput).current?.click()
      },
    }),
    []
  )

  const picked =
    (fromFolder: boolean) => (event: ChangeEvent<HTMLInputElement>) => {
      const files = Array.from(event.target.files ?? [])
      event.target.value = ""
      if (!into || files.length === 0) return
      onPicked(
        files.map((file) => ({
          file,
          relativePath: fromFolder
            ? file.webkitRelativePath || file.name
            : null,
        })),
        into.id
      )
    }
  const name = into?.name ?? ""

  return (
    <>
      <Input
        ref={fileInput}
        type="file"
        multiple
        accept={SOURCE_FILE_ACCEPT}
        className="sr-only"
        tabIndex={-1}
        aria-label={intl.formatMessage(
          {
            id: "sources_folder_upload_files_aria",
            defaultMessage: "Upload files into {name}",
          },
          { name }
        )}
        disabled={disabled}
        onChange={picked(false)}
      />
      <Input
        ref={(node) => {
          folderInput.current = node
          // React has no prop for it; Chromium picks a folder with it.
          node?.setAttribute("webkitdirectory", "")
        }}
        type="file"
        multiple
        className="sr-only"
        tabIndex={-1}
        aria-label={intl.formatMessage(
          {
            id: "sources_folder_upload_folder_aria",
            defaultMessage: "Upload a folder into {name}",
          },
          { name }
        )}
        disabled={disabled}
        onChange={picked(true)}
      />
    </>
  )
}
