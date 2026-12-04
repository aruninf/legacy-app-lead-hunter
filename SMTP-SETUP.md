# SMTP & Common Google Sheet Setup Guide

This guide shows how the team shares **one common Google Sheet** to prevent duplicate outreach and sends **reviewed** emails from **Microsoft 365** (`arunk@infinitysoftsystems.com`).

---

## 1. Set Up the Common Google Sheet (5 Minutes, One-Time)

1. Open [Google Sheets](https://sheets.google.com) and create a sheet named **`Legacy App Lead Hunter — Tracker`**.
2. Import [leads-tracker.csv](leads-tracker.csv) (`File -> Import -> Upload`) so everyone shares the exact 20 columns:
   `Date, Hunter, Country, App_Name, Play_Store_URL, Last_Updated, Legal_Entity, Website, Privacy_Policy_URL, Contact_Email, Phone, Decision_Maker, UI_AI_Pitch_Angle, Email_Subject, Email_Body, Mockup_Attached, Reviewed_By, Sent_By, Sent_At, Status`
3. Share the sheet with all 4 team members (**Editor** access).
4. **Prevent Overlap Automatically:**
   - Select Column `E` (`Play_Store_URL`) and Column `J` (`Contact_Email`) -> `Format -> Conditional formatting -> Custom formula`:
     - For `E2:E`: `=COUNTIF($E$2:$E, E2)>1` (highlights duplicate apps in red).
     - For `J2:J`: `=COUNTIF($J$2:$J, J2)>1` (highlights duplicate emails in red).
   - Add a **Dropdown** (`Data -> Data validation`) on Column `T` (`Status`) with:
     `Drafted, Mockup Ready, Approved, Sent, Followed Up, Replied, Handed to BD, Closed`

---

## 2. Configure Microsoft 365 SMTP (2 Minutes)

Create your local `.env` file (ignored by git so your password is never pushed):

```bash
cp .env.example .env
```

Edit `.env` with your Microsoft 365 details:

```env
SMTP_HOST=smtp.office365.com
SMTP_PORT=587
SMTP_USER=arunk@infinitysoftsystems.com
SMTP_PASS=your-microsoft-app-password
FROM_NAME=Arun Kumar | Infinity Soft Systems
FROM_EMAIL=arunk@infinitysoftsystems.com
REPLY_TO=arunk@infinitysoftsystems.com
TRACKER_CSV=leads-tracker.csv
```

### Optional: Automatic 2-Way Sync (Zero Manual Import/Export)

1. Open your Google Sheet -> **Extensions -> Apps Script**.
2. Paste the contents of [google-apps-script.gs](google-apps-script.gs) and click **Save**.
3. Click **Deploy -> New deployment -> Web app** (`Execute as: Me`, `Who has access: Anyone`).
4. Copy the Web app URL into `.env`:
   ```env
   GOOGLE_SHEET_WEBHOOK_URL=https://script.google.com/macros/s/YOUR_DEPLOYMENT_ID/exec
   ```
5. Restart `python3 dashboard.py` — you now get **Sync Local CSV to Sheet**, **Approve in Sheet**, and automatic **Sent** status updates in Google Sheets.

### Microsoft 365 Checklist (If Login Fails)
- **If MFA is enabled:** Create an **App Password** at [mysignins.microsoft.com/security-info](https://mysignins.microsoft.com/security-info) and paste it into `SMTP_PASS`.
- **Authenticated SMTP:** In Microsoft 365 Admin Center (`Users -> Active users -> [User] -> Mail -> Manage email apps`), make sure **Authenticated SMTP** is checked.

---

## 3. Daily Review & Send Flow (Zero Accidental Sends)

1. **Hunters** paste new `Drafted` rows into the common Google Sheet (never send directly).
2. **Designer** attaches 1-screen concepts to top leads and marks `Status = Mockup Ready`.
3. **Arun (Reviewer)** reviews `Email_Subject`, `Email_Body`, and `Contact_Email` in the Google Sheet, fills `Reviewed_By = Arun`, and changes `Status` to **`Approved`**.
4. **Launch the Dashboard GUI (Recommended):**
   ```bash
   python3 dashboard.py
   ```
   Open [http://127.0.0.1:8787](http://127.0.0.1:8787) to view live KPIs from your Google Sheet, spot duplicates, inspect `Email_Subject` / `Email_Body` in the review drawer, and send `Approved` leads via Microsoft 365 SMTP.
5. **Or Preview & Send via CLI:**
   Download the Google Sheet as `leads-tracker.csv` (`File -> Download -> Comma Separated Values (.csv)`), then run:
   ```bash
   python3 send_outreach.py
   ```
   This prints every `Approved` email without sending anything, and flags any duplicate `Play_Store_URL` or `Contact_Email` already marked `Sent`.
6. **Send Approved Emails via CLI:**
   ```bash
   python3 send_outreach.py --send
   ```
   This sends via Microsoft 365 (`STARTTLS`), updates `Status` to `Sent`, and records `Sent_By` + `Sent_At` in `leads-tracker.csv` (re-import or copy the updated `Sent` rows back to the Google Sheet).
