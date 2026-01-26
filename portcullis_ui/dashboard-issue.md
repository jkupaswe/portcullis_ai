Assignee: @darius-0x4d 
Priority: P0
Target: OfferLetR Pilot (Jan 26 2026)

---

## Summary

Build a dashboard that gives OfferLetR leadership visibility into AI-assisted code changes. The dashboard surfaces risk assessments made by the Portcullis agent and tracks when developers override safety blocks.

**Primary users:**
- **Desley (CEO):** Non-technical. Wants confidence that AI is helping, not hurting. Needs one-glance health indicators.
- **Martin (Tech Lead):** Technical. Needs to know where to focus code review and verify override approvals.

**Core question the dashboard answers:** *"Is AI helping us ship safely?"*

---

## Context

Portcullis is a VS Code agent that analyzes code changes before they happen. It:
1. Runs temporal analysis tools (revert history, dependencies, oscillation patterns)
2. Synthesizes findings into a risk level (LOW/MEDIUM/HIGH/CRITICAL)
3. Blocks HIGH/CRITICAL changes unless the developer provides an override justification

All of this generates telemetry events. The dashboard visualizes these events.

---

## Data Sources

Two telemetry events power the dashboard:

### `risk_assessed`
Fired every time the agent completes analysis.

```json
{
  "event": "risk_assessed",
  "properties": {
    "files": ["src/services/scip_service.py"],
    "risk_level": "high",
    "change_summary": "Convert index_repository from async to sync",
    "synthesis": "2 reverts + oscillation 0.80 + 4 dependents = high coupling risk",
    "signals": {
      "revert_count": 2,
      "oscillation_index": 0.80,
      "dependent_count": 4,
      "chestertons_fences": 73
    },
    "recommendation": "block",
    "timestamp": 1706454652
  }
}
```

### `clearance_override`
Fired when a developer overrides a block.

```json
{
  "event": "clearance_override",
  "properties": {
    "token": "PC-OVR-20260120-144530-d7e9f0a2",
    "files": ["src/services/scip_service.py"],
    "risk_level": "high",
    "change_summary": "Convert index_repository from async to sync",
    "risk_justification": "2 reverts + oscillation 0.80 + 4 dependents",
    "override_reason": "Martin approved for MVP deadline",
    "timestamp": 1706455530
  }
}
```

**Data source:** PostHog (already integrated)

---

## Requirements

### MVP Scope (P0 + P1)

#### 1. Summary Cards (P0)
Four cards at top of dashboard:

| Card | Value | Subtext |
|------|-------|---------|
| Changes Analyzed | `78` | "this week" |
| Override Rate | `30%` | "3 of 10 blocks" |
| HIGH/CRITICAL | `10` | "8 HIGH, 2 CRITICAL" |
| Blocks Accepted | `7` | "risky changes stopped" |

#### 2. Risk Distribution (P0)
Horizontal bar or 4 cards showing distribution:

```
🟢 LOW: 45 (58%)  🟡 MEDIUM: 23 (29%)  🟠 HIGH: 8 (10%)  🔴 CRITICAL: 2 (3%)
```

Color coding:
- LOW: Green (`#22c55e`)
- MEDIUM: Yellow (`#eab308`)
- HIGH: Orange (`#f97316`)
- CRITICAL: Red (`#ef4444`)

#### 3. Audit Log Table (P0)
Main table showing all events. Columns:

| Column | Source | Notes |
|--------|--------|-------|
| Time | timestamp | Relative ("2:45pm") or absolute |
| File | files[0] | Primary file, tooltip for multiple |
| Risk | risk_level | Emoji + color badge |
| Action | recommendation or "OVERRIDE" | PROCEED / BLOCK / OVERRIDE |
| Synthesis | synthesis | Truncated, expand on click |

**Row styling by action:**
- PROCEED: Default/white
- BLOCK: Light red background (`bg-red-50`)
- OVERRIDE: Light orange background (`bg-orange-50`) — NOT red

**Expandable row detail:**
- Full synthesis text
- All signals (revert_count, oscillation_index, etc.)
- Override reason (if applicable)
- Files list (if multiple)

**Filters:**
- Risk level (multi-select)
- Action type (PROCEED / BLOCK / OVERRIDE)
- Date range (24h / 7d / 30d / custom)

**Pagination:** 25 rows per page

#### 4. Hotspots Panel (P1)
List of files with most HIGH/CRITICAL events:

| File | Events | Status |
|------|--------|--------|
| scip_service.py | 5 | 🔥 Hot |
| api_handler.py | 3 | ⚠️ Warm |
| utils.py | 1 | ✓ Stable |

**Logic:**
- 🔥 Hot: 3+ HIGH/CRITICAL events in period
- ⚠️ Warm: 1-2 HIGH/CRITICAL events
- ✓ Stable: 0 HIGH/CRITICAL events

Click → filters audit log to that file

#### 5. Recent Overrides Panel (P1)
Quick list of recent overrides:

```
2:45pm  scip_service.py  🟠 HIGH  "Martin approved..."
11:30am auth.py          🔴 CRIT  "Emergency fix..."
```

Click → expands full override detail

#### 6. Time Range Selector (P1)
Dropdown in header: `[Last 7 days ▼]`
Options: 24 hours, 7 days, 30 days, Custom

---

### Out of Scope (V2)

- Health score (composite metric)
- Oscillating code report
- Dependency risk map visualization
- Override justification categorization
- Slack/email notifications
- Multi-repo support
- Mobile responsive design
- User authentication (internal tool for pilot)

---

## Wireframe

```
┌─────────────────────────────────────────────────────────────────────────┐
│  PORTCULLIS                                        [Last 7 days ▼]      │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐    │
│  │ Changes     │  │ Override    │  │ HIGH/CRIT   │  │ Blocks      │    │
│  │     78      │  │ Rate: 30%   │  │     10      │  │ Accepted: 7 │    │
│  │  this week  │  │ 3 of 10     │  │  8 H / 2 C  │  │             │    │
│  └─────────────┘  └─────────────┘  └─────────────┘  └─────────────┘    │
│                                                                         │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │  🟢 45 (58%)   🟡 23 (29%)   🟠 8 (10%)   🔴 2 (3%)              │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                                         │
│  ┌─────────────────────────┐  ┌──────────────────────────────────┐    │
│  │  HOTSPOTS               │  │  RECENT OVERRIDES                │    │
│  │  ─────────────────────  │  │  ────────────────────────────────│    │
│  │  scip_service.py  🔥 5  │  │  2:45pm scip_service.py 🟠       │    │
│  │  api_handler.py   ⚠️ 3  │  │  "Martin approved for MVP"       │    │
│  │  utils.py         ✓ 1   │  │                                  │    │
│  │                         │  │  11:30am auth.py 🔴              │    │
│  │                         │  │  "Emergency fix PROD-123"        │    │
│  └─────────────────────────┘  └──────────────────────────────────┘    │
│                                                                         │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │  AUDIT LOG                                     [Filter ▼] [Search]│  │
│  ├──────────────────────────────────────────────────────────────────┤  │
│  │  Time     File               Risk   Action     Synthesis         │  │
│  ├──────────────────────────────────────────────────────────────────┤  │
│  │  2:45pm   scip_service.py    🟠    OVERRIDE   "2 reverts + 4..." │  │
│  │  2:30pm   scip_service.py    🟠    BLOCK      "oscillation 0.8"  │  │
│  │  1:15pm   utils.py           🟢    PROCEED    "stable history"   │  │
│  │  12:00pm  api_handler.py     🟡    PROCEED    "3 deps, tests ok" │  │
│  │  ...                                                              │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                     [< 1 2 3 ... 10 >] │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## Visual Design Notes

### Status Colors
| Status | Background | Border | Text |
|--------|------------|--------|------|
| PROCEED | white | gray-200 | gray-800 |
| BLOCK | red-50 | red-200 | red-800 |
| OVERRIDE | orange-50 | orange-200 | orange-800 |

### Risk Level Badges
| Level | Background | Text |
|-------|------------|------|
| 🟢 LOW | green-100 | green-800 |
| 🟡 MEDIUM | yellow-100 | yellow-800 |
| 🟠 HIGH | orange-100 | orange-800 |
| 🔴 CRITICAL | red-100 | red-800 |

### Key UX Point
**OVERRIDE ≠ Error.** Override is a legitimate workflow path (developer got approval, documented reason). Use orange, not red. It means "authorized risk," not "violation."

---

## Tech Stack (Suggested)

- **Framework:** React 18
- **Styling:** Tailwind CSS + shadcn/ui
- **Data:** PostHog API (query events)
- **Hosting:** Vercel
- **Auth:** None for MVP (internal tool, URL shared with OfferLetR team)

---

## Acceptance Criteria

### Desley (CEO) can:
- [ ] See risk distribution within 5 seconds of page load
- [ ] Understand if override rate is healthy (10-25%) or concerning (50%+)
- [ ] See how many AI-assisted changes happened this week
- [ ] Drill into any override to read the justification

### Martin (Tech Lead) can:
- [ ] Identify which files are hotspots needing review
- [ ] Find overrides that cite his approval
- [ ] Filter audit log by risk level and action type
- [ ] See full synthesis and signals for any event

### Technical:
- [ ] Dashboard loads in <3 seconds
- [ ] Audit log handles 1000+ events without performance issues
- [ ] Filters update URL (shareable links)
- [ ] Works in Chrome and Safari

---

## Open Questions

1. **Real-time vs polling?** Should dashboard auto-refresh? Suggest: poll every 60 seconds, or manual refresh button.

2. **Empty states?** What to show when no data exists yet? Suggest: friendly onboarding message.

3. **Export?** Does Desley want to export data to CSV? Suggest: V2.

4. **Dark mode?** Suggest: Not for MVP.

---

## Timeline

| Milestone | Target |
|-----------|--------|
| Wireframe review | Jan 22 |
| P0 components complete | Jan 26 |
| P1 components complete | Feb 5 |
| OfferLetR feedback session | Feb 10 |
| Polish + bug fixes | Feb 14 |

---

## Resources

- **PostHog project:** @darius-0x4d 's invite link: https://us.posthog.com/signup/019bd760-c544-0000-f418-a5d8c201b8d6

---

## Notes for Darius

The dashboard is the "proof" that Portcullis provides value. Desley needs to feel confident that:
1. The team is using AI assistance (volume)
2. Risky changes are being caught (blocks)
3. Overrides are documented and reasonable (audit trail)

Keep it clean and scannable. Desley should understand the health of their codebase in one glance. Martin should be able to drill down when needed.

The override panel is particularly important — it shows that developers aren't just ignoring warnings, they're documenting why they're proceeding. That's the accountability story.

Let me know if you need clarification on any telemetry fields or have questions about the data structure.

## Reply from Darius

<img width="801" height="567" alt="Image" src="https://github.com/user-attachments/assets/28550d68-4659-4f5e-9e33-d7f634d0c996" />

My wireframe is super similar to what you already have. I drew my original on paper and thought of flows/user interactions for the components. I'll list my thoughts out by component below


## Audit Log
- I think the audit log should have its own dedicated page that shows the items in the log table more in depth. The page can have each file as a code view and then the in depth details from the audit log for that specific file can be shown. The file information would be shown based off the selected commit hash, so the most recently committed version of the file would be shown initially, but users could select previous commit hashes to go back in time to see previous audit/Portcullis info about a file at that point in time

## Hot Spots
- Clicking rows in the hot spots table would take you to the full page Audit view
- I don't think the rows in this table should expand. I'm not sure what additional info an expanded view would show that the audit log doesn't already show

## Overrides
- Clicking rows in the hot spots table would take you to the full page Audit view for the same reasons as above

### Questions
1. How many overrides should show? Should a user be able to scroll the panel and view all overrides in a time period?

## Overview Cards
- Subtext should change based off the time-range selected in the global page filter

## Risk Distribution
- Currently have placed at the very top of the page above the cards. The mindset is that the bar would give you a very quick way of telling what the current state of the app is for the timeframe and then you look lower on the page for more info. 
  -  I don't imagine the at a glance version of the bar to have any interactability (static only)

### Questions
1. What are the risk distributions of? What does it tell you that the Overview cards don't? Should it be a chart rather than an at a glance widget?


## Other Thoughts
- I think we should standardize on the wording that's used throughout the dashboard. Right now we have: Hot, Warm Stable, Low - Critical, and then also emojis associated with them
  -  Do we need this many categories? What's the difference between high and critical?
  - All risk levels need clear definitions
 - Where are users expected to spend most of their time? What's the most important component of this dashboard? 
 - Override should be a completely different color than orange. I think when you need to quickly identify information, orange will be too similar to yellow or red, especially within a table. 
 
## Thoughts on the Tech Stack:
 - Vercel is very user friendly and has a lot of nice things built in in terms of deployments and ease of extension integrations, but once you break out of their free plan limits, it's extremely expensive. Vercel is also somewhat finicky if you don't use NextJS on their platform
   - Alternatives to Vercel really depend on our needs and if we need to support more than a static site. Fly.io is another popular alternative that's a little cheaper
 - For the framework I agree with React, but would be interested in trying TanStack Start since it has a lot of things already preset such as state management, data fetching, authentication, etc. I also have experience with SSR through NextJS and SSG with React Router/Remix as well
 - For styling, Tailwind + ShadCN for components is the best way to go for open source design systems. Tailwind will give us dark theme and mobile first styling by default

## Reply from Justin

Let’s go with Vercel for the pilot. The free tier will more than cover OfferLetR’s usage, and your familiarity means we ship faster. If we get to a point where Vercel costs are a problem, that’s a good problem — means we have paying customers. We can migrate then. For now, speed takes precedents over cost optimization.

For framework: If you’re fastest with Next.js, use that. If TanStack Start interests you and you think it won’t slow you down, I’m open to it — but default to what you know.

For Auth: A private link is the way to go. Primarily the CEO and CTO are the main ones viewing the board so do not need anything too intricate for the pilot. 

You make a valid point standardizing our wording is important. I am going to work on this today and update the team for their thoughts on the vocabulary and respective definitions we use for these risks/alerts. 

As it stands now this is the diff between critical and high risk. 
- HIGH = One major risk signal (e.g., 3+ reverts OR 10+ dependents)
- CRITICAL = Multiple compounding signals (e.g., reverts AND high oscillation AND dependencies)



Darius’s Questions — Answers
“How many overrides should show?”
- Show 5 most recent in the panel. If possible make it expandable to show the full audit history showing all overrides changes. 

“What are risk distributions of? What does it tell you the cards don’t?”
- Distribution shows shape of risk. Cards show totals. Example: 78 changes analyzed (card) but 58% were LOW (distribution). The distribution answers “are we mostly safe or mostly risky?” at a glance.

“Should it be a chart?”
- Horizontal stacked bar is fine. Not interactive for MVP. Just visual weight.

“Where are users expected to spend most time?”
- Audit log. That’s where the pilot customer CEO/CTO drills in when they see an override. The top-level cards/distribution are “health check,” the audit log is “investigation.”

“Do we need this many categories?”
- Keep all four risk levels (they map to real signals). Simplify actions to three: PROCEED / BLOCK / OVERRIDE


**Priority components needed for dashboard implementation**: Audit log > Override panel > Risk distribution > UI Cards > Hotspots