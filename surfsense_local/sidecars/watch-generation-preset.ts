/**
 * llama-server reads its per-model arguments from a preset INI **once, at
 * startup**: appending a section while it runs does not surface the model,
 * measured. The API rewrites that file whenever it installs a model or reprices
 * one, so the router has to be restarted to see it.
 *
 * Same shape as watchImageModel, and for the same reason: the API is the
 * authority, and a change is user-initiated and rare, so the few seconds of lag
 * cost nothing.
 */
import { join } from "node:path"

import { fileStamp } from "./file-stamp.ts"
import { LLAMACPP_SIDECAR, PRESET_FILE, llamacppSpec } from "./llamacpp.ts"
import type { WatcherOptions } from "./supervisor.ts"

// A poll, not a push: one local stat every few seconds, and no IPC channel.
const POLL_MS = 5000

/** Restart llama-server whenever the API rewrites its preset; returns the stop. */
export function watchGenerationPreset(options: WatcherOptions): () => void {
  const { ctx, control, stopping, pollMs = POLL_MS } = options
  if (ctx.llamacppModelsDir == null) return () => {}
  const preset = join(ctx.llamacppModelsDir, PRESET_FILE)
  let current = fileStamp(preset)

  /** Restart llama-server if the preset file's stamp changed. */
  const reconcile = async () => {
    if (stopping()) return
    const stamp = fileStamp(preset)
    if (stamp === current) return
    current = stamp

    if (control.running.has(LLAMACPP_SIDECAR)) await control.stop(LLAMACPP_SIDECAR)
    // Shutdown may have started while we waited for the old server to stop.
    if (stopping()) return
    const spec = llamacppSpec(ctx)
    if (spec) control.start(spec)
  }

  // A slow stop can span several polls. Only one may replace the server.
  let inFlight = false
  const timer = setInterval(async () => {
    if (inFlight) return
    inFlight = true
    try {
      await reconcile()
    } catch {
      // Mid-write or mid-restart; the next tick tries again.
    } finally {
      inFlight = false
    }
  }, pollMs)
  timer.unref()
  return () => clearInterval(timer)
}