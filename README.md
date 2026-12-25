# Pentair Cloud for Home Assistant

Experimental fork of [SPD13/pentair_cloud](https://github.com/SPD13/pentair_cloud) for the IntelliFlo3 (IF31). This uses Pentair's unofficial cloud API over the internet. It does not communicate over RS-485. Tested offline against Home Assistant Core 2026.2.3 with simulated responses. Live sign-in and pump commands still require verification.

## Install or update

1. Back up Home Assistant and disable automations that operate the pump during testing.
2. Copy the entire `custom_components/pentair_cloud` folder into `/config/custom_components/`, replacing the upstream folder if present. Both use the same domain. Keep only one copy and avoid automatic updates from the original repository.
3. Restart Home Assistant. Under Settings → Devices & services, add PentairCloud if it isn't configured. Sign in with the Pentair Home account. Existing UI entries migrate after successful sign-in.
4. Compare connectivity, program and telemetry with Pentair Home. With the pool equipment ready for normal operation, supervise a start and stop from the pad and verify both in Pentair Home and at the pump before enabling automations. Keep local controls accessible.

## Controls and feedback

Each enabled program (1–8) has a switch. Turn it on to select it directly, including while a different program is running. Turn off the active program to request a stop. Starts are limited to one per pump every 30 seconds and require a successful poll with online status. Stops bypass the start cooldown. Reload the integration after adding new programs.

All switches reflect the latest poll. Sending a command leaves their on/off states intact while Pentair processes it. For example, when P5 is running and you request P6, P5 stays on until a poll reports a change. Ending P6 may return directly to P5 if its schedule is still active. Missing program feedback still produces `unknown`, and an offline pump or failed poll makes program entities unavailable.

Three read-only entities help automations track each pump independently.

| Entity | Example during a switch from P5 to P6 |
| --- | --- |
| Active program | `P5 - Schedule` with `program_number: 5`. Shows `No active program` if all configured programs report off. |
| Requested program | `P6 - Override` with `requested_program: 6` and `requested_state: on`. A stop targets the program being stopped with `requested_state: off`. Shows `No request` when clear. |
| Command pending | On while waiting for a confirming poll, including after a write error. |

One shared poll runs every minute. A command schedules extra checks beginning after five seconds. The switches and the three entities above share the pump's `command_status` attribute.

| Status | Meaning |
| --- | --- |
| `idle` | No command issued since setup. |
| `pending` | Waiting for a poll to confirm a request. |
| `uncertain` | A write failed and the pump may have applied part of the change. |
| `reported` | An online poll observed the requested program state. |
| `unconfirmed` | A successful poll after the 30-second deadline could not confirm the request. |

For automations, use Active program's numeric `program_number` and `command_status` together. After a start request, wait for `reported` and the expected number. A stop can be confirmed while another program is running. Command pending turning off alone can also mean a timeout. Use a bounded wait and check the pump if confirmation fails. Writes are never automatically retried.

Command attributes can change without a program change. To trigger only on switch state changes, specify `to: "on"` or `to: "off"` in Home Assistant. For a handoff between programs, watch Active program instead of combining updates from several switches.

Sensors include watts, speed (%), estimated flow (GPM), pressure (psi), alarm code, alarm and connectivity. Cloud reports can be delayed. A selected program does not prove water flow. Keep independent local flow interlocks for heaters and chemical dosing.

## Credentials and testing

The config entry stores a username and Cognito refresh token. Treat the token as a password. Protect Home Assistant storage and backups. Older backups may still hold the original password. Sign in again when prompted. Avoid verbose AWS or HTTP debug logging.

With Home Assistant Core and the dependencies in manifest.json installed, run `python -m unittest discover -s tests -v`. The tests use no real credentials or hardware.
