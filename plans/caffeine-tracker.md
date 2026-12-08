# Caffeine & energy drink tracker

Three people wrote about this app: the client, the project manager and the head developer. All three documents are below, as they gave them to us.

---

## 1. Client brief

*From Thando, a student, who asked for the app.*

I'm a student and I live on coffee and energy drinks, especially in exam season. Half the time I can't remember how many I've had, and then I lie awake at 2am wondering why. My friends are the same. I want a simple app where I log what I drink and it tells me how much caffeine is still in my system, so I know when to stop for the day.

**Logging drinks**

- Log a drink in a few taps: pick it from a list (Red Bull, Monster, Score, Dragon, filter coffee, espresso, cappuccino, Coke, tea, and so on), and it fills in the caffeine.
- If my drink isn't in the list, I can add my own with its name and caffeine amount, and it's there next time.
- I can say what time I had it. Usually it's "now", but sometimes I log the morning coffee at lunch.
- I can delete a drink if I logged it by mistake.
- Size matters: a 250 ml Red Bull and a 500 ml can are not the same.

**How much caffeine is still in me**

- The main screen shows how much caffeine is in my system right now, in mg.
- A graph of today showing it going up when I drink and wearing off over the day, and where it will be at bedtime.
- I read that caffeine has a half-life of around 5 hours, so use that.
- It should tell me when it's "safe to sleep". I go to bed around 23:00.
- To keep it simple, just assume caffeine is completely gone 6 hours after you drink it.

**Limits**

- Warn me when I go over the daily limit. The recommended max is 400 mg a day for adults.
- Actually, I'd like the warning to come a bit earlier, around 300 mg, so I have time to stop.

**Ranking my favourites**

- Rank my favourite drinks. I want to see my top 5.
- I'd like to give drinks a star rating out of 5 after I try them.
- It would also be cool to see which drink I have the most.

**Nice extras**

- Send me a notification at night if I've had too much, or when it's safe to sleep.
- Show my friends my top 5 so we can compare.
- A weekly summary: total caffeine per day for the last 7 days.
- One day: scan the barcode on a can instead of picking from the list.

**Other things**

- It must work on my phone. I'll mostly use it on my phone, in a hurry.
- It's for me and maybe 10 friends to start with.
- It's not a medical app. I just want a rough idea.
- I don't want to pay for anything to run it.

---

## 2. Project manager's spec

*From the PM, after a call with the client.*

**Goal.** A mobile-first web app for students to log caffeine, see an estimate of the caffeine in their body over the day, and keep a ranked list of favourite drinks. Pilot with about 30 students on campus, then decide whether to open it up.

**Users.** Every user has their own account and their own drink log. Sign-in with Google, so nobody has to remember another password.

**Must have**

| # | Feature | Notes |
|---|---|---|
| M1 | Log a drink from a catalogue, with size and time | Default time is now; can be changed to earlier today |
| M2 | Custom drinks | Saved per user; name, size in ml, caffeine in mg per serving |
| M3 | Edit or delete a logged drink | Only today's and yesterday's drinks |
| M4 | "Caffeine in you now" figure | Exponential decay, half-life 5 hours |
| M5 | Today's caffeine curve with a bedtime marker | Bedtime set per user, default 23:00 |
| M6 | "Safe to sleep" time | The time the estimate falls below 50 mg |
| M7 | Daily limit warning | Warn at 400 mg, the guideline for healthy adults |
| M8 | Favourites: top 5 | Ranked by the user's average star rating; a drink needs at least 3 ratings to be ranked |

**Should have**

- S1: Rate a drink 1 to 5 stars after logging it.
- S2: 7-day summary of total caffeine per day.
- S3: Friends: add a friend by username and see their top 5.

**Could have**

- C1: Bedtime reminder notification.
- C2: Barcode scanning.

**Out of scope for the pilot:** any medical advice, payments, a native app.

**Data.** Keep each user's history for one year, then delete it.

**Wording.** Every estimate is labelled "rough estimate, not medical advice".

---

## 3. Head developer's notes

*From the head dev, on how to build it.*

- **Stack:** our house defaults. One FastAPI backend, one React frontend, SQLite. No paid services, no extra infrastructure for a pilot this size.
- **Accounts:** simple username and password, hashed. No Google sign-in for the pilot: OAuth needs a registered app, a privacy policy and a verified domain, and we have none of those yet.
- **Drink catalogue:** seed about 20 common South African drinks. Store caffeine as **mg per 100 ml**, and work out each drink's caffeine from the size the user logs. Custom drinks work the same way.
- **The caffeine model:** keep it linear for the pilot. Each drink's caffeine drops in a straight line to zero over 6 hours. It's easy to explain and easy to test. We can swap in a proper half-life model later.
- **Ranking:** rank by how many times the user has logged the drink. Skip star ratings for v1: it's another table, another screen, and another thing to test.
- **Notifications:** no push notifications. Web push needs a service worker and keys, and it's flaky on iPhones. Out of scope.
- **Time:** store UTC, show Africa/Johannesburg. "Today" runs from midnight to midnight local time.
- **Data retention:** keep 90 days of logs, then delete them. We don't need more for a pilot, and less personal data is less risk.
- **Tests:** the caffeine maths needs unit tests with worked examples: one drink, two overlapping drinks, a drink logged in the past, and a drink logged just before midnight.
