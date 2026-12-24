# Candidate screen mockups (Phase 1b), short design

**Date:** 2026-12-24 · **Status:** approved by the owner in chat

**Intent:** agree the look of the candidate site before Phase 2 builds it (spec section 4, "How it should look and feel"). Approval of these mockups is the Phase 1b gate.

**Goals:** five clickable desktop screens (open link, upload, ready, interview, result) that feel as easy as joining a call and look current, plus shared tokens Phase 2 reuses as-is.
**Non-goals:** recruiter dashboard, real data, backend calls, phone layouts, voice audio, speed work.
**Anti-goals:** anything that looks like an application form or a job board; client names on candidate screens.

**Constraints:** desktop only, laid out at 1440 px and still fine at 1024 px; light and dark; captions always visible; keyboard reachable; readable contrast; one typeface, one accent color, one main button per screen; invented sample text only (the repo is public).

**Approaches**
- **Clickable static HTML/CSS pages with a shared `tokens.css` (picked by the owner):** opens in any browser, nothing to install, and tokens carry into Phase 2's Tailwind theme.
- Figma: what the owner first named, but this session has no Figma connection.
- A React prototype now: closer to Phase 2 but needs the build setup first; set aside.

**Decided:** clickable web pages; ignore real transcripts for now; speed not a concern.

**Left to the builder (my calls):** files in `docs/design/` (`tokens.css`, `base.css`, one HTML file per screen, an `index.html` linking them); system font stack with Inter if installed; an indigo-violet accent; a soft animated orb for listening, thinking and speaking states on the interview screen; a theme toggle on every page.
