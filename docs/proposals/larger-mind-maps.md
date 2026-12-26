---
status: proposed
tracking: https://github.com/MODSetter/SurfSense/issues/2554
code:
  - surfsense_local/frontend/src/features/studio/viewers/
---

# A larger view for Studio mind maps

A wide map shrinks to fit the right panel. Zooming in hides the outer branches, even with the panel dragged as wide as it goes.

Add **View larger mind map** beside **Fit mind map**. Open a dialog that uses the space in the current window. Render the same saved outline with the existing viewer and fit it to the larger area on open. Keep zoom, pan, folding, Fit and the accessible outline available.

The dialog starts with the whole map each time. Closing it with Escape or Close returns focus to the trigger and leaves the panel's zoom and folded branches alone. No new generation, second window, file export or change to other viewers.

Check with a wide sample outline. The larger view should show all branches at a more readable scale. Fold a branch in the panel, open and dismiss the dialog, then check that the panel still shows that branch folded.
