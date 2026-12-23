"""Offline regression tests using HA classes and simulated Pentair responses."""
import unittest
from unittest.mock import Mock, patch

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from custom_components.pentair_cloud import Coordinator, config_flow, pentaircloud as api
from custom_components.pentair_cloud.binary_sensor import BINARY_SENSOR_TYPES, PentairCloudBinarySensor
from custom_components.pentair_cloud.sensor import SENSOR_TYPES, PentairCloudSensor
from custom_components.pentair_cloud.switch import PentairCloudSwitch


def row(active=0, online=True):
    values = {"s14": active, "zp1e13": "1", "zp2e13": "1", "s26": "453",
              "s19": "605", "s18": 829, "s17": 1620, "s20": 0}
    return {"deviceId": "p", "online": online,
            "fields": {k: {"value": v} for k, v in values.items()}}


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.hub = api.PentairCloudHub("user", "token")
        self.hub.devices = {"p": "Pool"}

    def test_discovery(self):
        self.hub.devices = {}
        device = {"deviceId": "p", "status": "ACTIVE", "deviceType": "IF31",
                  "productInfo": {"nickName": "Pool"}}
        self.hub._request = Mock(side_effect=[
            {"data": [device, dict(device, deviceType="other", deviceId="x")]},
            {"response": {"data": [row()]}}])
        pump = self.hub.poll()["p"]
        self.assertEqual(self.hub.devices, {"p": "Pool"})
        self.assertEqual((pump.flow_gpm, pump.motor_speed_pct, pump.pressure_psi),
                         (45.3, 60.5, 16.2))
        self.assertIsNone(api.parse_status("Pool", row(None)).programs[1].running)

    def test_commands(self):
        self.hub._request = Mock(return_value={"data": {"code": "set_device_success"}})
        self.hub.command("p", 2, True)
        self.hub.command("p", 2, False)
        self.assertEqual([c.args[2]["payload"] for c in self.hub._request.call_args_list],
                         [{"zp2e10": "3"}, {"p2": "99"}, {"zp2e10": "2"}, {"p2": "1"}])

    def test_partial_failure_no_retry(self):
        self.hub._request = Mock(side_effect=[
            {"data": {"code": "set_device_success"}}, {"data": {"code": "error"}}])
        with self.assertRaises(api.CloudError):
            self.hub.command("p", 1, True)
        self.assertEqual(self.hub._request.call_count, 2)

    def test_redirect_blocked(self):
        self.hub._credentials = Mock()
        self.hub.auth = self.hub.client = Mock()
        with patch.object(api.requests, "request", return_value=Mock(status_code=302)) as send:
            with self.assertRaises(api.CloudError):
                self.hub._request("GET", "/")
            self.assertFalse(send.call_args.kwargs["allow_redirects"])
            self.assertEqual(send.call_args.kwargs["timeout"], (5, 15))


class ControlTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.hass = HomeAssistant("/tmp")
        self.hub = Mock()
        self.co = Coordinator(self.hass, Mock(pref_disable_polling=False), self.hub)
        self.addCleanup(self.co.cancel_followup)
        await self.refresh()
        self.switch = PentairCloudSwitch(self.co, "p", 2, "Spa")

    async def refresh(self, active=0, online=True):
        self.hub.poll.return_value = {"p": api.parse_status("Pool", row(active, online))}
        await self.co.async_refresh()

    async def test_change_and_stop(self):
        self.assertEqual(self.switch.unique_id, "pentair_p_2")
        self.assertFalse(self.switch.is_on)
        await self.switch.async_turn_on()
        self.hub.command.assert_called_once_with("p", 2, True)
        self.assertIsNone(self.switch.is_on)
        await self.refresh()
        self.assertIsNone(self.switch.is_on)
        await self.refresh(1)
        self.assertTrue(self.switch.is_on)
        with self.assertRaises(HomeAssistantError):
            await self.switch.async_turn_on()
        await self.switch.async_turn_off()
        self.hub.command.assert_called_with("p", 2, False)
        await self.refresh(-1)
        self.assertFalse(self.switch.is_on)

    async def test_offline(self):
        sensor = PentairCloudSensor(self.co, "p", SENSOR_TYPES[0])
        connected = PentairCloudBinarySensor(self.co, "p", BINARY_SENSOR_TYPES[1])
        self.assertEqual(sensor.native_value, 829)
        await self.refresh(1, False)
        self.assertFalse(connected.is_on)
        self.assertFalse(self.switch.available)
        self.assertIsNone(sensor.native_value)
        with self.assertRaises(HomeAssistantError):
            await self.switch.async_turn_on()
        self.hub.command.assert_not_called()

    async def test_unconfirmed(self):
        self.hub.command.side_effect = RuntimeError("private")
        with self.assertRaises(HomeAssistantError) as caught:
            await self.switch.async_turn_on()
        self.assertNotIn("private", str(caught.exception))
        self.assertIsNone(self.switch.is_on)
        self.co.pending["p"] = (2, True, 0)
        await self.refresh()
        self.assertEqual(self.switch.extra_state_attributes["command_status"], "unconfirmed")
        self.hub.command.assert_called_once()

    async def test_config(self):
        flow = config_flow.ConfigFlow()
        flow.hass = self.hass
        flow.context = {"source": "user"}
        with patch.object(flow, "_async_abort_entries_match"), patch.object(
                config_flow, "sign_in", return_value="refresh"):
            result = await flow.async_step_user({"username": "name", "password": "secret"})
        self.assertEqual(result["data"], {"username": "name", "refresh_token": "refresh"})

    async def test_failed_poll(self):
        self.hub.poll.side_effect = api.CloudError("private")
        with self.assertLogs("custom_components.pentair_cloud", level="ERROR") as logs:
            await self.co.async_refresh()
        self.assertFalse(self.switch.available)
        self.assertNotIn("private", str(logs.output))
        with self.assertRaises(HomeAssistantError):
            await self.switch.async_turn_on()
        self.hub.command.assert_not_called()

    async def test_unknown_connectivity(self):
        await self.refresh(0, None)
        with self.assertRaises(HomeAssistantError):
            await self.switch.async_turn_on()
        self.hub.command.assert_not_called()
