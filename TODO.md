# Shoreline: things to fix

## Open

(nothing open)

## Done

- [x] (fixed 2026-12-01) **Open dropdown lists show underneath the option below them.** Seen in Hollow Knight's
  Goal list: the next row's "Not included" dropdown covers part of the list ("Dream No More").
  It isn't only how it looks: the covered choices can't be clicked either, because clicks go to
  the row on top. So some choices can't be picked with the mouse at all. Likely cause: each option row fades in with an animation that keeps its end state
  (`.opt.reveal`, `animation: rowin … both`). That gives every row its own stacking layer, so a
  list can't rise above the row after it, whatever its `z-index`. Possible fix: lift the row
  that has an open dropdown above its neighbours (`.opt:has(.dd.open) { position: relative; z-index: 40; }`),
  or drop the animation's fill once it finishes.
  It happens with **every** pop-up list in the options, not just dropdowns. The item-name
  suggestions under "Start with these items" are cut off by the next box ("Mothwing Cloak"
  placeholder) the same way. The fix has to cover the name-suggestion list (`.opt.names`) and
  any row with an open list, then be checked on all of them: choice dropdowns, the Setup
  dropdown, the "exact / random" dropdown next to numbers, and name suggestions.

- [x] (fixed 2026-12-01) **Message boxes show an empty grey button next to OK.** Seen on "Add your game first
  (+ Add a game)…" from Join a game, and it will be on every OK-only message (`tell()`). It's
  the Cancel button with its text cleared: `ask()` hides it with the `hidden` attribute, but
  `.btn { display: inline-block }` overrides `hidden`, so it still shows. Fix: add
  `.btn[hidden] { display: none; }` (or hide it with `style.display`). Clicking it does the same
  as Cancel, which for a plain message does nothing harmful, but it shouldn't be there.
