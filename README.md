# Daily Claim Mechanism Auditor

## Overview

Many services grant a **daily claim** (e.g., a reward, a quota, or a health point).  
The *obligation* is the right to receive that claim every day after it has been
assigned to a user/account.

This library **audits** a list of such obligations **offline** – it never makes
network requests, does not log in, and does not actually claim anything.
It merely checks that the **declared mechanism** (cron, API‑trigger, manual,
or none) exists in the data and that the mechanism has successfully run
recently.

### What the auditor does

| Verdict                     | Meaning                                                                 |
|-----------------------------|-------------------------------------------------------------------------|
| `expired`                   | The obligation’s expiry date is in the past. No mechanism problem.    |
| `assigned_no_mechanism`     | An obligation is assigned but the mechanism type is `"none"`.         |
| `mechanism_never_ran`       | The mechanism was declared but has never succeeded.                    |
| `missed_yesterday`          | The last successful run is 2 – `stale_after_days‑1` days ago.          |
| `stale_success`             | The last successful run is at least `stale_after_days` days ago.             |
| `covered`                   | The last successful run is yesterday or today – the obligation is covered. |

The auditor also **estimates** how many days have been missed and the
corresponding monetary/value loss (`missed_days * daily_value`).  
The estimate is **continuous**, not a cumulative count of every single missed
day.

### Why this differs from “auto‑claim” tools

* **No login / no network traffic** – the auditor works on static data only.  
* **No actual claim execution** – it does **not** try to claim the reward.  
* **Evidence boundary** – `mechanism_type` is a declared property; the auditor
  cannot prove the mechanism truly runs, only that a record of a successful
  run exists.

## Installation

```bash
# The project is pure‑Python, no external dependencies
git clone <this-repository-url>
cd daily-claim-mechanism-auditor
```

## Usage Example

```python
import datetime
from src.auditor import audit_obligations, summarize

today = datetime.date(2023, 1, 10)  # example fixed date

# Example obligations (normally loaded from a database or CSV)
obligations = [
    {
        "name": "Reward A",
        "assigned_date": datetime.date(2023, 1, 1),
        "mechanism_type": "cron",
        "last_success_date": datetime.date(2023, 1, 9),
        "daily_value": 2.5,
        "expiry": None,
    },
    {
        "name": "Reward B",
        "assigned_date": datetime.date(2023, 1, 5),
        "mechanism_type": "none",
        "last_success_date": None,
        "daily_value": 1.0,
        "expiry": None,
    },
]

results = audit_obligations(obligations, today, stale_after_days=3)
summary = summarize(results)

print("Audit results:")
for r in results:
    print(r)

print("\nSummary:")
print(summary)
```

## Verdict Table

| Verdict                 | Severity | Reason (one‑sentence)                               |
|------------------------ |----------|------------------------------------------------------|
| `expired`               | low      | Obligation has expired.                              |
| `assigned_no_mechanism` | critical | Obligation assigned without any mechanism.           |
| `mechanism_never_ran`   | high     | Mechanism declared but never succeeded.              |
| `missed_yesterday`      | medium   | Missed claim(s) in recent days.                      |
| `stale_success`         | high     | Last successful run is stale.                        |
| `covered`               | ok       | Recent claim covered the obligation.                 |

## Testing

The test suite uses the standard library’s `unittest`.

```bash
python -m unittest discover -s tests
```

All tests run **offline**, without any external calls.

## Configuration Example

See `config.example.yaml` for the shape of a configuration file.  
Numeric fields are commented with example values.

---
*This project is a **static auditor** – it does not interact with any live service.*
