---
name: doc-style
description: >-
  Write and revise docs in a terse style: short sentences, nothing said twice,
  every term defined, only known facts. Use when writing or revising a doc file
  (README, spec, plan, requirements doc), or a doc is too long, wordy or hard
  to follow. Not for PR bodies (github-pr).
---

# Doc style

## Workflow

1. Settle scope from the request:
   - Who reads it, and how: on a call, async, or as reference.
   - The one decision or action it serves.
   - What belongs in another doc. Leave that out.
2. Write with the rules below.
3. Re-read the draft against each rule before handing it over. Count the words
   in any sentence that looks long; agents misjudge length.
4. In chat, list each item you cut and why. Cut content may belong in another
   doc; the list keeps it from being lost.

## Length

- Cut content, not just words. A short doc says fewer things.
- No intro that restates the title. No closing summary.
- Context covers only what this doc's decision needs.
- Comparing items on the same attributes? Use a table, not paragraphs.
- A section longer than a screen gets split or cut.

## Sentences

- Mostly under 15 words. None over 20. One idea each.
- Lead each section with its point. Reasons follow.
- Plain words: "use", not "leverage"; "because", not "due to the fact that".
- Active voice. Name who does it.
- One hedge at most. "May" is enough.
- A bullet is one line where possible. A bullet that needs a paragraph is a section.
- Table cells are fragments, not sentences.

## Nothing twice

- Each paragraph adds something no other paragraph, table or drawing says.
  If it adds nothing, delete it.
- No pointer or recap lines: "see below", "as mentioned above", "in summary".
- A drawing replaces prose rather than illustrating it. Use the same labels in
  the drawing and the text.

## Facts and terms

- In a doc, only facts you have. Never fill a row or detail with "unknown", "TBD" or "assumed".
- A guess that matters: ask the user before writing it in. Label it if they agree.
- Spell out every abbreviation and coined label at first use: "single sign-on (SSO)".
  Never invent shorthand like "Phase-1b" or "the sync" without saying what it is.
- Self-contained. The reader follows the point without opening another doc.
  Cite a source; don't lean on a doc that may change.

## Revising

- A principle the user states for one spot applies to the whole doc. Sweep every
  section, table and drawing, and report each place changed.
- After removing items, renumber lists, fix cross-references and update drawing labels.

## Examples

```text
Bad:  In order to keep effort low, it is important to note that we will leverage
      the login page that the three apps already share, as mentioned above.
Good: Three apps already share one login page. Phase 1 reuses it.

Bad:  ## Phase 2
      As the summary says, phase 2 adds bulk export for the support team.
Good: ## Phase 2
      For the support team. Exports a whole search result as one file.

Bad:  | Option A | This would let us move faster but might potentially add some risk. |
Good: | Option A | Faster; more risk |

Bad:  Ship v1 behind the SSO gate.
Good: Ship version 1 only to users who sign in with single sign-on (SSO).

Bad:  | Billing app | Uses the shared login (assumed) |
Good: Leave the billing app out. Ask the user whether it uses the shared login.
```
