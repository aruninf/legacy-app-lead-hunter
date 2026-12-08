# Legacy App Lead Hunter — AI Agent Setup Guide

![Legacy App Lead Hunter](assets/lead-hunter-hero.png)

An autonomous outbound lead-generation skill for finding outdated commercial mobile apps (**last updated 2022–2024**), extracting verified company contacts from Google Play, company websites, and privacy policies, and generating tailored UI/UX + AI modernization outreach emails for the **Infinity Soft Systems** mobile team ([aruninf.github.io](https://aruninf.github.io/)).

> **Team Portfolio & Credibility Reference:** [aruninf.github.io](https://aruninf.github.io/) — Led by Arun Kumar (Team Lead, Mobile App, Infinity Soft Systems). 100+ apps published, 30K+ real users across Flutter, React Native, and Native iOS & Android (including *Pawpular*, *Disport*, *YourFish*, *The Platform NZ*, and *Jobwish*), powered by AI-accelerated delivery.
>
> **Why we run this & how it works:** Read [MISSION.md](MISSION.md) for why our Mobile Team runs this alongside BD, [PLAN.md](PLAN.md) for the step-by-step team workflow, [SMTP-SETUP.md](SMTP-SETUP.md) for Microsoft 365 SMTP + shared Google Sheet setup, and [SKILL.md](SKILL.md) for the AI agent instructions.

---

## 1. Quick Setup by AI Agent Tool

Clone this repository first:
```bash
git clone https://github.com/aruninf/legacy-app-lead-hunter.git
cd legacy-app-lead-hunter
```

### Option A: Claude Code (Global or Project Skill)

Copy `SKILL.md` into your Claude skills directory so it triggers automatically whenever you ask to hunt apps or inspect a Play Store URL:

```bash
# Install globally for all projects
mkdir -p ~/.claude/skills/legacy-app-lead-hunter
cp SKILL.md ~/.claude/skills/legacy-app-lead-hunter/SKILL.md
```

*Test it:* Run `claude` and type:

> `Hunt 5 outdated Australian Pty Ltd apps on Google Play last updated in 2023 or 2024.`

---

### Option B: Gemini CLI

Install into your Gemini CLI extensions/skills directory or reference it in your workspace `GEMINI.md`:

```bash
mkdir -p ~/.gemini/skills/legacy-app-lead-hunter
cp SKILL.md ~/.gemini/skills/legacy-app-lead-hunter/SKILL.md
```

*Test it:* Run `gemini` and type:

> `Use legacy-app-lead-hunter to inspect https://play.google.com/store/apps/details?id=com.surecritic.surecritic`

---

### Option C: Cursor / GitHub Copilot / OpenAI Codex

Add `SKILL.md` as an agent rule in your workspace so your IDE or CLI agent follows it automatically:

* **Cursor:**
```bash
mkdir -p .cursor/rules
cp SKILL.md .cursor/rules/legacy-app-lead-hunter.mdc
```

* **GitHub Copilot:**
```bash
mkdir -p .github
cp SKILL.md .github/copilot-instructions.md
```

* **OpenAI Codex:**
```bash
cp SKILL.md AGENTS.md
```

---

## 2. Core Prompts Your Team Can Run Daily

### 1. Discover New Outdated Apps by Country

> `Hunt 5 outdated Australian Pty Ltd apps on Google Play last updated in 2023 or 2024.`
> `Hunt 5 outdated US LLC or Inc. B2B apps on Google Play last updated in 2023 or 2024.`
> `Hunt 5 outdated UK Ltd or Canadian Inc. apps on Google Play last updated in 2023 or 2024.`

### 2. Inspect a Play Store Link & Generate Cold Email

> `Inspect https://play.google.com/store/apps/details?id=<package_id> — verify the last updated date, extract website, privacy policy, address, decision maker, and write a personalized cold outreach email.`

### 3. Extract Info from a Pasted "About the developer" Block

> `Extract the website, privacy policy, and outreach email for this developer block: [paste Play Store developer info]`

### 4. Find App Links Directly in Terminal (`hunt_apps.py`)

Run this command in your terminal to hunt 2022–2024 commercial apps by country (`au`, `us`, `gb`, `ca`, `za`) without needing any app name:

```bash
python3 hunt_apps.py --country au --target 5
python3 hunt_apps.py --country us --target 5
python3 hunt_apps.py --country gb --target 5
python3 hunt_apps.py --country ca --target 5
```

![Terminal Hunt Command Output](assets/terminal-hunt-preview.svg)

### 5. Auto-Playing Play Store Walkthrough

![Play Store Guide](assets/play-store-guide.gif)

[Watch / Download Full HD MP4](Play%20Store%20Guide.mp4)

---

## 3. 4-Person Team Daily Workflow (Zero Overlap)

![4-Step Team Workflow](assets/workflow-overview.svg)

Use your spare hours after daily client deliverables by splitting into 4 lanes:

| Team Member | Role & Assigned Lane | Daily Output |
| --- | --- | --- |
| **Ram Niwas** (Sr. Flutter) | **Hunter (Australia & UK)** — `Pty Ltd` & UK `Ltd` apps + Flutter 1-screen concepts | 5 verified lead cards + concepts |
| **Saurav Kumar** (React Native) | **Hunter (USA & Canada)** — `LLC` & `Inc.` B2B apps + RN 1-screen concepts | 5 verified lead cards + concepts |
| **Gurbir Singh** (QA) | **Verification & Follow-Up** — Audits Play Store dates, active websites, Privacy Policies & 4-day follow-ups | 100% verified tracker + follow-ups |
| **Arun Kumar** (Team Lead) | **Review, Approval & BD Handoff** — Reviews emails in Dashboard (`Approved`), sends via SMTP, hands warm replies to BD | Final sign-off + warm handoffs |

---

## 4. Quality Checklist Before Sending Any Email

* [ ] **Last Updated Date** on Google Play is strictly **2022, 2023, or 2024** (never 2025/2026).
* [ ] **Company Website is Active** (confirm active business operations—skip dead startups).
* [ ] **Privacy Policy Checked** for hidden operations emails, ABN/ACN/EIN, and head office address.
* [ ] **Email Mentions Specific App Features** (not a generic template), offers a free 1-screen UI concept, and includes our team portfolio ([aruninf.github.io](https://aruninf.github.io/)).

---
**Author & Keywords:** Arun Kumar (`aruninf`) · `arunandroid` · `androidarun` · `arun android` · `arundidauli` · `android arun` · `arun kumar`
