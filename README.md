# Pentair Cloud for Home Assistant

Experimental fork of [SPD13/pentair_cloud](https://github.com/SPD13/pentair_cloud) for the IntelliFlo3 (IF31). This uses Pentair's unofficial cloud API over the internet. It does not communicate over RS-485. Tested offline against Home Assistant Core 2026.2.3 with simulated responses. Live sign-in and pump commands still require verification.

## Install or update

1. Back up Home Assistant and disable automations that operate the pump during testing.
2. Copy the entire `custom_components/pentair_cloud` folder into `/config/custom_components/`, replacing the upstream folder if present. Both use the same domain. Keep only one copy and avoid automatic updates from the original repository.
3. Restart Home Assistant. Under Settings → Devices & services, add PentairCloud if it isn't configured. Sign in with the Pentair Home account. Existing UI entries migrate after successful sign-in.
4. Compare connectivity, program and telemetry with Pentair Home. With the pool equipment ready for normal operation, supervise a start and stop from the pad and verify both in Pentair Home and at the pump before enabling automations. Keep local controls accessible.

## Controls and feedback

Each enabled program (1–8) has a switch. Turn it on to select it directly, including while a different program is running. Turn off the active program to request a stop. Starts are limited to one per pump every 30 seconds and require a successful poll with online status. Stops bypass the start cooldown. Reload the integration after adding new programs.

One shared poll runs every minute. Pending commands trigger additional checks beginning after five seconds. Switches show unknown during confirmation. The pump-wide `command_status` attribute shows pending, uncertain after a write error, reported when online cloud data matches, or unconfirmed on a successful mismatched poll after 30 seconds. Failed polls make entities unavailable. Writes are never automatically retried. A failed second request can leave a partially applied change. Check the pump before trying again.

Sensors include watts, speed (%), estimated flow (GPM), pressure (psi), alarm code, alarm and connectivity. Cloud reports can be delayed. A selected program does not prove water flow. Keep independent local flow interlocks for heaters and chemical dosing.

## Credentials and testing

The config entry stores a username and Cognito refresh token. Treat the token as a password. Protect Home Assistant storage and backups. Older backups may still hold the original password. Sign in again when prompted. Avoid verbose AWS or HTTP debug logging.

With Home Assistant Core and the dependencies in manifest.json installed, run `python -m unittest discover -s tests -v`. The tests use no real credentials or hardware.
