# Candidate Screen Mockups Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Five clickable static candidate screens plus shared design tokens, for the owner to approve.

**Architecture:** Plain HTML and CSS in `docs/design/`, a small inline script only for the theme toggle and the interview screen's state demo. No build step; opened from disk in the browser pane.

**Tech Stack:** HTML5, CSS custom properties, vanilla JS.

**Spec:** `docs/superpowers/specs/2026-12-24-candidate-mockups-design.md` (and `docs/spec.md` section 4).

## Global Constraints

- Desktop only: designed at 1440 px, no horizontal scroll at 1024 px.
- Light and dark themes from the same tokens; toggle on every page, remembered in `localStorage`.
- One typeface, one accent color, one primary button per screen.
- Captions always visible on the interview screen; every control reachable by keyboard with a visible focus ring; body text contrast at least 4.5:1.
- Invented sample text only. No client names, no real candidate data.
- Nothing that looks like an application form.
- Do not touch `app/`, `evals/`, `tests/`, `pyproject.toml` or `uv.lock` (main session is working there). Commit nothing unless the owner asks.

## Review Focus

1. 1024 px width: layouts still fit without horizontal scroll. Checked by resizing in the browser.
2. Dark theme: every text and border token has a dark value; no white flashes. Checked by toggling on every screen.
3. Keyboard only: Tab reaches every control in order with a visible ring. Checked by tabbing each screen.
4. Reduced motion: the orb stops animating under `prefers-reduced-motion`.
5. Long names and answers: captions and the result summary wrap without overflow.

---

### Task 1: Tokens and base styles

**Files:** Create `docs/design/tokens.css`, `docs/design/base.css`, `docs/design/index.html`

- [ ] Tokens: color (bg, surface, text, muted, border, accent, accent-contrast, success), type scale (12–48 px), spacing (4 px steps), radius, shadow, motion durations, each with light and dark values under `[data-theme="dark"]`.
- [ ] Base: reset, page shell (top bar with product mark and theme toggle, centered content column), buttons (primary, quiet), card, chip, focus ring, reduced-motion rule.
- [ ] `index.html` lists the five screens and the token swatches.
- [ ] Verify: open in browser pane, toggle theme, check contrast visually.

### Task 2: Screens

**Files:** Create `docs/design/1-welcome.html`, `2-resume.html`, `3-ready.html`, `4-interview.html`, `5-result.html`

- [ ] Welcome: one line of what this is, how long it takes, "Get started".
- [ ] Resume: one drop zone (PDF or Word), the file chosen state, "Continue".
- [ ] Ready: three plain sentences on AI, transcript and human review; mic level check; "Start conversation".
- [ ] Interview: central orb with listening, thinking and speaking states (demo buttons cycle them), live captions of the last lines, time left, Pause and Type instead; typing panel opens in place.
- [ ] Result: short profile summary, up to three matches with one reason each (roles described generically), next steps.
- [ ] Each screen links to the next, so the flow is clickable end to end.
- [ ] Verify against Review Focus 1–5 in the browser pane at 1440 and 1024 px, light and dark.
