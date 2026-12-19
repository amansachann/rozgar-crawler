# JobPilot

Checks ~138 company career portals every 15 minutes on GitHub Actions, finds **new**
SDE-2 / backend jobs in Pune, Hyderabad, Mumbai, Gurugram, Bengaluru or remote India,
and sends them to your Telegram and (optionally) your email. It also tells you when a company's endpoint breaks.

- `targets.yaml`: the companies (grouped by ATS)
- `filters.yaml`: locations and title keywords
- `state/`: what has been seen and endpoint health (committed by the workflow; job ids and dates only)

## Setup (one time, ~10 minutes)

1. **Create the bot.** In Telegram, open **@BotFather**, send `/newbot`, pick a name and a
   username. BotFather replies with a token like `123456789:AA...`. Keep it private.
2. **Get your chat id.** Send any message (e.g. "hi") to your new bot. Then open
   `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` in a browser and find
   `"chat":{"id":123456789,...}`. That number is your chat id.
3. **Push this folder to a new GitHub repo** (public is fine: Actions minutes are free
   and nothing secret is ever written to the repo).
4. **Add two secrets:** repo → *Settings* → *Secrets and variables* → *Actions* →
   *New repository secret*:
   - `TELEGRAM_BOT_TOKEN` = the BotFather token
   - `TELEGRAM_CHAT_ID` = the number from step 2
5. **Email too (optional, free).** With Gmail:
   - Turn on 2-Step Verification for the Google account (needed for app passwords).
   - Open <https://myaccount.google.com/apppasswords>, create an app password named
     `JobPilot`, and copy the 16-character password. It only lets apps send/read mail;
     you can revoke it there any time.
   - Add secrets, same place as step 4:
     - `SMTP_USER` = your Gmail address (mail is sent from it)
     - `SMTP_PASSWORD` = the app password (not your normal Google password)
     - `EMAIL_TO` = where to send (optional; defaults to `SMTP_USER`; comma-separate several)
   - Another provider: also set `SMTP_HOST` and `SMTP_PORT` (465 = SSL, 587 = STARTTLS).

   Telegram and email are independent: set up one or both. A job counts as delivered when
   at least one of them accepted it.
6. **Enable Actions:** open the *Actions* tab and click *I understand my workflows, go ahead and enable them*.
7. **First run:** *Actions* → *JobPilot poll* → *Run workflow*.
   - Tick **dry_run** first if you want to see the messages in the log without sending anything.
   - The first real run stores every current matching job as a **baseline** and sends no job
     alerts (no flood). From then on you only get jobs posted after that run.
   - Each run shows a table (company, status, jobs returned, matching, new) in its *Summary*.

After that it runs by itself every 15 minutes. GitHub's scheduler is best effort: runs are
sometimes 5–20 minutes late.

## What you get

On Telegram:

- `🚨 N nayi jobs`: one block per job (company, title, location, posted, link). Pune and
  Hyderabad first. With 5 or fewer jobs each one has an **Apply** button.
- `❌ <Company> endpoint 3 baar se fail: <reason>`: sent at 3 failures in a row, again at 12.
- `✅ <Company> wapas chal gaya`: when it works again.
- A short daily digest after 21:00 IST: companies OK / failing, new jobs today and this week.

By email: the same things, one mail per run. New jobs come as a table (company, title
link, location, posted) with the subject `🚨 N nayi jobs: <companies>`.

Nothing new and nothing broken means no message.

## Add a company

Add one line under the right block in `targets.yaml`, commit, push:

```yaml
greenhouse:
  - {company: NewCo, token: newco}           # boards.greenhouse.io/newco
lever:
  - {company: NewCo, slug: newco}            # jobs.lever.co/newco
ashby:
  - {company: NewCo, org: newco}             # jobs.ashbyhq.com/newco
smartrecruiters:
  - {company: NewCo, id: NewCo1}             # jobs.smartrecruiters.com/NewCo1
workday:
  - {company: NewCo, host: newco.wd5.myworkdayjobs.com, site: External}
```

For Workday, `host` and `site` come from the careers URL
`https://newco.wd5.myworkdayjobs.com/External`. A new company is baselined on its first run
(no flood). Sites without one of these ATSs need a small adapter in `jobpilot/adapters/`.

To stop polling one company without deleting it, add `disabled: true` and a `reason:`.

## Edit filters

Everything is in `filters.yaml`: cities, title keywords to include, words to exclude
(whole-word, so "staff" does not drop "Member of Technical Staff", and "VP" does not drop
"AVP"). Commit and push; the next run uses it.

## Pause

*Actions* → *JobPilot poll* → `···` (top right) → **Disable workflow**. Enable it again the
same way. While paused nothing runs; when you resume, jobs posted in between show up as new.

## Run locally

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
```

```bash
.venv/bin/python -m jobpilot.main --dry-run                       # all companies, print only
```

```bash
.venv/bin/python -m jobpilot.main --dry-run --only "Mastercard,Stripe"   # debug one or two
```

```bash
.venv/bin/python -m pytest -q
```

`--dry-run` prints the Telegram messages (and the emails, if `SMTP_USER`/`SMTP_PASSWORD` are set) and does not save state, so it is safe to run any time.

## Notes

- Requests per company per run: 1–2 (Workday: 2 searches, up to 3 pages each; a few
  HTML sites read 2–4 small pages). A company that answers HTTP 429 gets one retry after the
  wait it asks for (up to 20s); a second 429 skips it for an hour.
- **Workday** rate-limits all its `*.myworkdayjobs.com` sites together, and GitHub's runner
  IPs are shared, so Workday is polled at most 2 companies at a time and 1 request per second
  across the whole run. A full run takes about 2–3 minutes because of this. Each run polls only
  15 Workday companies, the ones not tried for longest, and stops after three 429s, so each one
  comes up about once an hour. A 429 alone sends a fail alert only after a day without a good poll.
- **Microsoft** sits behind bot protection and sometimes answers 429 / a block page; that
  shows up as a health alert, never a crash.
- 11 companies are listed but **disabled** (Standard Chartered, Meta, Flipkart, ...): no usable feed yet; see `reason` in `targets.yaml`.
- GitHub disables scheduled workflows in public repos with no activity for 60 days. The
  state commits this workflow makes normally keep the repo active; if GitHub ever emails
  that the workflow was disabled, re-enable it on the Actions tab.
- No paid services, no logins, nothing is ever applied to.
