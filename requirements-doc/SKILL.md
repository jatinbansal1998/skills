---
name: requirements-doc
description: >-
  Write and revise an early product requirements and phase-planning doc: what
  each phase delivers for users, with no design. Use when asked for a
  requirements doc, planning doc or phase plan, or to plan what each phase
  picks up. Not for design docs, RFCs or implementation plans.
---

# Requirements doc

The first doc a team discusses, before any design exists. Readers talk it
through live on a call. Design comes later and may change a lot.

## Workflow

1. Load the `doc-style` skill, from this skill's own repo. If it is missing,
   stop and ask the user to install it; do not install it yourself. They run
   `gh skill install jatinbansal1998/skills doc-style --scope user` (or
   `npx skills add jatinbansal1998/skills -g -s doc-style`). Then read
   `~/.agents/skills/doc-style/SKILL.md` directly: a skill installed mid-session
   may load only in the next one. Its rules apply to every line; this skill
   adds what the doc contains.
2. Collect the facts: teams, their existing systems, what each team needs. Ask
   the user about gaps instead of filling them.
3. Copy [assets/template.md](assets/template.md) and fill it in.
4. Sweep every section, table and drawing for the out-of-scope items below. Cut
   each one and list it in chat, so the design doc can pick it up.

## Content

- Product requirements only: what the product must do for users and the business.
- Leave out how it is built or protected:
  - Components, services, storage, queues, schemas, APIs, contracts, SDKs.
  - Formulas and algorithms. State the rule instead: "reorder just enough
    stock to get back to the target level".
  - Risk handling and resilience: stale or out-of-order data, retries, on-call
    paging, kill switches, shadow mode, audit trails, dashboards, latency
    targets, concurrency rules.
- No "done when", exit criteria or success metrics until the user asks. Done is
  defined later.
- Cite another team's requirements doc as a source if useful. Never cite an
  earlier design doc; it may change.

## Structure

The template holds the sections in order. Rules for filling them:

- **Summary:** one line saying what each phase delivers.
- **Context:** only what is known about existing systems.
- **Phase order:** each phase does the least-effort work that gets the next team
  live. Reuse what teams already have.
- **Phases:** at least three. Each says who it's for, what it must do, and what
  is explicitly not in it.
- **Behaviour:** only where the user asks how something works (how a refund
  splits across two payment methods, say). Give the rules and a worked example, not formulas.
- **Points for discussion:** one row per open choice. Leave Decision empty for
  the meeting. Under the table, short reasoning per point. Add a worked
  comparison when numbers make the trade-off clear.
- **Requirement to phase:** every requirement, its phase and its source.
- **Open questions:** each with why it matters and who answers it.
- **Drawings:** a phase roadmap, plus a flow for behaviour that branches or loops.

## Examples

```text
Bad:  Phase 1 adds an ExportService that writes files to S3 through a queue and
      retries failed jobs three times. Done when p99 export time is under 5 s.
Good: Phase 1: support agents can export any search result as one file.

Bad:  | Billing team | Needs export (assumed) |
Good: Leave the billing team out. Open question: does billing need export?
```
