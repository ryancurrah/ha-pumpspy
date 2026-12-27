# PumpSpy for Home Assistant

Brings [PumpSpy](https://www.pumpspy.com/) and Pitboss+ sump pump monitors into Home Assistant.

This is a rewrite of [Crewski/Pumpspy-HA](https://github.com/Crewski/Pumpspy-HA), which worked out how the PumpSpy API behaves. It also builds on ideas from that project's pull requests and forks by [aschoorl](https://github.com/aschoorl), [j2deen](https://github.com/j2deen) and [digitalvir](https://github.com/digitalvir).

> [!WARNING]
> PumpSpy's servers do not support encryption, so your password is sent as plain text. Use a password you don't use anywhere else.

> [!IMPORTANT]
> Readings come from PumpSpy's cloud every 5 minutes, and its servers are sometimes down. Don't rely on this as your only flood alarm.

## Install

**HACS:** add `https://github.com/ryancurrah/ha-pumpspy` as a custom repository of type Integration, then install **PumpSpy**.

**By hand:** copy `custom_components/pumpspy` into the `custom_components` folder in your Home Assistant config.

Restart Home Assistant, then go to **Settings → Devices & services → Add integration → PumpSpy** and sign in with your PumpSpy app account. Every monitor at every location is added.

## What you get

Each monitor only gets the entities it supports.

| | |
|---|---|
| **Alerts** | High water, power loss, excessive current, excessive run time. With a battery backup: main and backup pump failure, battery problem, and backup current and run time |
| **Each pump** | Last cycle, how long it ran, and cycles and water pumped today, this week (from Monday) and this month |
| **Battery backup** | Charge and voltage |
| **Diagnostics** | Connected, signal strength, last contact, last read |

## When PumpSpy is down

PumpSpy often drops connections for a while in the evening. The integration tries both of PumpSpy's ports, then keeps the last readings for 90 minutes before showing the entities as unavailable. **Last read** shows how old the readings are.

## Moving from Pumpspy-HA

This uses a new domain (`pumpspy` instead of `pumpspy_ha`), so entities and history don't carry over. Remove the old integration, then add this one.

## Development

```console
pip install -r requirements_test.txt
ruff check . && ruff format --check .
pytest
```
