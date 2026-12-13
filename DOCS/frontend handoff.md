# PokkhoAI frontend handoff

Date: December 10, 2026

## How to work (please follow this)

- Start every task from the latest main: `git checkout main`, `git pull origin main`, `git checkout -b <task-name>`.

- One branch and one PR per task. Don't combine tasks.

- Run `git pull --rebase origin main` before every push. Never use `git push --force`.

- Test locally with `MOCK_AUTH=true npm run dev` (spell it exactly, or the login will try the real backend). Don't commit `.env.local` and don't set `MOCK_AUTH` on Vercel.

- Don't touch the backend folder. Everything below is frontend only.

- Test slow behavior on the Vercel preview too (browser dev tools, Network tab, Slow 3G).

## Already merged (don't redo)

Role chooser page removed, forgot password link and page, kept values and red borders on a failed login, English and Bangla font setup, loading skeletons for the main pages, lawyer profile dropdown and `/profile` page, and the favicon.

Rejected and discarded: bigger Bangla font sizes (body 22px and so on). They made the buttons and the overall look too big. The current Bangla sizes (body 18px, small 16px) stay.

---

## Unfinished work

### A. Loading state for slow backend buttons (the main task)

Right now a slow request freezes the page and blocks navigation, because the buttons call Next.js server actions. The fix is a shared component plus a route handler for each action.

1. Check whether `frontend/src/components/ui/LongActionButton.tsx` exists. If not, create it.

   - Props: `label`, `runningLabel`, `note`, `stillWorkingNote`, `errorLabel`, `retryLabel`, `endpoint`, `body`, `onDone`.

   - It does a `fetch` POST, disables the button, shows a spinner, the running label, a seconds counter, and an extra "still working" line after 20 seconds.

   - On failure it shows a red message with a Retry button.

   - On success it calls `router.refresh()`.

2. For each slow action in `frontend/src/app/lawyer/actions.ts`, create a route handler at `frontend/src/app/api/<name>/route.ts` that makes the same backend call with the same session auth, and add `export const maxDuration = 300;` (lower it to 60 if Vercel complains). Keep the old server action in place but unused.

3. Switch each button to `LongActionButton`. Buttons to cover:

   - Run analysis

   - Build strategy

   - Generate or regenerate summary

   - Share with client

   - Document upload and processing

   - Reset client password

   - Any other button that waits on the backend

   The translation keys live in `i18n.ts`, so add English and Bangla texts for every new label.

4. Links that open heavy pages, such as "View summary", need a pending state. Use `useLinkStatus` from `next/link` in a small `PendingLink` component, so the click shows a spinner immediately.

5. Acceptance test: press the button, see the spinner and the timer, and open Dashboard and Clients while it runs. A new result appears when it finishes, and a failure shows Retry.

### B. "Server is waking up" banner (never done)

The backend is on Render, so the first request can take a long time. Add a banner "Server is waking up, please wait..." when any request takes longer than 4 seconds. Start with the login forms, since the login is where users hit it first. Also show a spinner on the Sign in button.

### C. Things to verify on the live site

- The tab icon shows up (hard refresh or private window).

- The red borders appear on a wrong password with the real backend. In the "server not reachable" case they don't appear, which is probably fine. Decide whether you want them on every error.

- The client login shows "ask your lawyer to reset it" instead of a forgot password link. This is because clients get their password from the lawyer.

---

## New tasks

### 1. Hero landing page at `/`

- The root URL redirects to `/lawyer/login` now. Replace it with a landing page: logo, headline, a short sentence, and an embedded YouTube video explaining the app.

- Two videos: one for lawyers and one for clients. Use two tabs, "I'm a lawyer" and "I'm a client", that switch the video. Each tab has a Log in button going to the right login page.

- Use `youtube-nocookie.com` embeds with `loading="lazy"`, a 16:9 responsive wrapper, and a `title` on the iframe. Keep the two video IDs in one constant at the top of the file, so they're easy to swap later.

- Make `/` public in the route access logic (`proxy.ts` and `routeAccess.ts`), since it redirects today. Check that logged-in users hitting `/` still go to their dashboard, if that's what you want.

- Texts in English and Bangla, and the language toggle at the top.

### 2. Count badges between matters and clients

When a client is assigned to a matter, a number must appear:

- On the client list: the number of matters per client (1, 2, and so on).

- On the matter list: the number of clients per matter.

The Client column in My Matters shows "—" for every case right now, which is related.

- First check what the existing API responses return. If the counts or the links are already in the data, just display them. If not, compute them from the lists you already load (count matters per client id).

- If neither works, don't change the backend. Write down which field is missing and tell the backend owner.

- Also refresh the counts after assigning or removing (`router.refresh()`).

### 3. More case types in "New case"

Turn the case type field into a searchable dropdown (type to filter) with an "Other" option that lets the lawyer type their own. Give each type a Bangla and an English name.

Starter list, to be reviewed by someone who knows the law before the demo:

- **Civil:** title suit, partition suit, money suit, specific performance, injunction, declaration, eviction and rent control, pre-emption

- **Land:** mutation (namjari), record or khatian correction, survey tribunal cases

- **Criminal:** murder, bail, cheque dishonour (Negotiable Instruments Act), narcotics, women and children repression, cyber and ICT offences, anti-corruption, special powers

- **Family:** divorce, dower, maintenance, child custody and guardianship, dissolution of marriage

- **Succession:** inheritance, probate, succession certificate

- **Writ:** writ petition (High Court Division)

- **Commercial and financial:** money loan court (Artha Rin), company and winding up, arbitration, banking, insolvency

- **Labour and service:** labour court, administrative or service tribunal

- **Tax:** income tax, VAT, customs

- **Other:** consumer rights, environment, intellectual property

### 4. Stay on the same tab after reloading

On a matter page (Hearings, Documents, Facts, Analysis), a reload always jumps back to Facts. Store the active tab in the URL (`?tab=hearings`), read it on load, and update it with `router.replace(..., { scroll: false })` when the user switches. If a specific hearing is open, keep its id in the URL as well. Check the same behavior on the other pages that have tabs.

### 5. The logout dropdown is hard to click

The menu under the avatar works only near the top, and when the mouse moves a little lower it closes. The likely cause (not confirmed, check the code) is a hover-based dropdown with a gap between the avatar and the menu (margin or offset), so the mouse leaves the hover area on the way down.

- Make it open on click and close only on an outside click or Escape.

- Remove any gap between the trigger and the menu (use padding, not margin).

- Make each menu item a full-width row, at least 40px tall, so the whole row is clickable.

- Check it on both mouse and touch.

### 6. Profile page should be the Settings page

Interpretation of the request, to be confirmed: clicking **Profile** opens the Settings content, with the "Settings" title removed, and the **Language card** (the EN / বাংলা block) removed from this page. Everything else stays the same as Settings.

- Reuse the Settings page's components in `/profile`, don't copy the code.

- Rename the page heading to "My Profile" (or hide the heading).

- Hide the Language card on `/profile` only. The Settings page itself stays unchanged.

---

## Other things noticed

- **Matter names in My Matters:** each matter shows a long UUID as the green link, with the real name (for example "10% matter") in small black text underneath. Make the name the link and hide the UUID, or show it in small gray text.

- **Sidebar footer:** it shows "Test user" twice. If the second line is meant to be the email or role, fix the fallback.

- **Dependencies:** `npm install` reported 8 vulnerabilities, one of them critical. Run `npm audit` and fix what's safe before the submission.

- **Cleanup:** close the old PR #28, and delete the old branches (`backup-*`, `update-profile`) once everything is merged.

## Open questions

- What should the Bangla/English toggle look like on the new hero page?

- Should the Language card really be removed from the profile page?

- Should the red borders show on every login error, or only on wrong credentials?

