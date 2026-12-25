---
name: vnext-hardware-report
description: Record what happened on the real SL-DZ1200 turntable and choose the next test. Use when the user reports a result from the unit (installed a version, a card or song worked or failed, a display message, pads flashing) or asks what to try next on the hardware.
---

# Record a report from the real unit

Reports from the real unit are rare and cannot be repeated by Claude. Keep them exact, and never mix them with simulation results.

## 1. Get the facts

Needed: which build (the two lines below DZ1200), what was tried, what happened. Useful where relevant: card size and format, file bit rate and sampling rate, tempo, the exact display text, which pads were lit or flashing.

Ask only for what is missing and changes the conclusion, in one message. Write "not reported" for the rest; do not fill gaps with assumptions. Nothing below DZ1200 is itself a finding: "Which firmware is running" in `docs/modifying.md` says what it can mean.

If the unit does not start or an update failed, **help first**: `docs/rollback.md`, "When something goes wrong", and `docs/firmware-update.md`, "What the pads mean". Record afterwards.

## 2. Write it down

First in `docs/modifying.md`:

- a row with the date in "What is known from the real unit": what was seen, then what follows from it, kept apart;
- "What only the real unit can tell": remove or narrow a question only if the report really answers it. One song that plays does not settle decoder speed at +16 % tempo;
- the status note at the top, if it is no longer true;
- the same statement elsewhere: search `docs/` and `mod/README.md` for "simulated", "not yet confirmed" and the version number.

Then update the bugs and tests in `docs/backlog.md`, by the rules at its end.

Update the project memory about the state of the real turntable too. Do not commit unless asked.

## 3. If something went wrong

Compare it with the known limits and display messages in `docs/modifying.md`. If it is new, reproduce it in the simulator before changing code. If the simulator does not show it, say so: that is a difference between model and hardware, and worth recording.

## 4. Suggest the next test

Suggest one test, with the steps, the expected result, and what a failure would mean. Take it from the tests in `docs/backlog.md` and the order in "Trying it on the turntable, in small steps". Prefer tests that need no new installation, and prove the way back to the original firmware before riskier ones.
