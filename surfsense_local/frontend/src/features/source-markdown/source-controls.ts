import type { ControlsConfig } from "streamdown"

// Copy stays. A code block's own download button would read "Download file"
// beside the preview's header button, when the file itself is what to download.
export const SOURCE_CONTROLS: ControlsConfig = {
  code: { copy: true, download: false },
}
