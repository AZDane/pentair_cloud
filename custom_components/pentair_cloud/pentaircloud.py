"""Blocking Pentair client. Run on an executor, never on the HA event loop."""
from dataclasses import dataclass
import time
from urllib.parse import quote

import boto3
from botocore.exceptions import ClientError
from pycognito import Cognito
import requests
from requests_aws4auth import AWS4Auth

AWS_REGION = "us-west-2"
AWS_USER_POOL_ID = "us-west-2_lbiduhSwD"
AWS_CLIENT_ID = "3de110o697faq7avdchtf07h4v"
AWS_IDENTITY_POOL_ID = "us-west-2:6f950f85-af44-43d9-b690-a431f753e9aa"
AWS_COGNITO_ENDPOINT = "cognito-idp.us-west-2.amazonaws.com"
PENTAIR_ENDPOINT = "https://api.pentair.cloud"
PENTAIR_DEVICES_PATH = "/device/device-service/user/devices"
PENTAIR_DEVICES_2_PATH = "/device2/device2-service/user/device"
PENTAIR_DEVICE_SERVICE_PATH = "/device/device-service/user/device/"

class AuthExpired(Exception):
    """A new sign-in is required."""


class CloudError(Exception):
    """No usable response. Never include the raw response or credentials."""


def _auth_error(err):
    return isinstance(err, ClientError) and err.response.get("Error", {}).get("Code") in {
        "NotAuthorizedException", "UserNotFoundException", "PasswordResetRequiredException"
    }


def sign_in(username, password):
    """Exchange the password once. Never persist it."""
    try:
        client = Cognito(AWS_USER_POOL_ID, AWS_CLIENT_ID, username=username)
        client.authenticate(password)
        if not client.refresh_token:
            raise CloudError
        return client.refresh_token
    except Exception as err:
        if _auth_error(err):
            raise AuthExpired from None
        raise CloudError from None


@dataclass(frozen=True)
class Program:
    name: str
    running: bool | None


@dataclass(frozen=True)
class Pump:
    nickname: str
    programs: dict[int, Program]
    online: bool | None
    power_watts: int | None
    motor_speed_pct: float | None
    flow_gpm: float | None
    pressure_psi: float | None
    alarm_code: int | None


def parse_status(nickname, row):
    fields = row["fields"]

    def value(key):
        return fields.get(key, {}).get("value")

    def measure(key, divisor):
        raw = value(key)
        return None if raw is None else float(raw) / divisor

    online = str(row.get("online")).lower()
    online = {"true": True, "1": True, "false": False, "0": False}.get(online)
    active = int(value("s14")) + 1 if value("s14") is not None else None
    programs = {}
    for i in range(1, 9):
        if str(value(f"zp{i}e13")) == "1":
            programs[i] = Program(str(value(f"zp{i}e2") or i),
                                  None if active is None else i == active)
    return Pump(nickname, programs, online, measure("s18", 1),
                measure("s19", 10), measure("s26", 10), measure("s17", 100),
                int(value("s20")) if value("s20") is not None else None)


class PentairCloudHub:
    def __init__(self, username, refresh_token):
        self.username = username
        self.refresh_token = refresh_token
        self.client = None
        self.expiry = 0
        self.devices = {}

    def _credentials(self):
        if self.client is None:
            self.client = Cognito(AWS_USER_POOL_ID, AWS_CLIENT_ID,
                                  username=self.username, refresh_token=self.refresh_token)
        if not self.client.access_token:
            self.client.renew_access_token()
        elif self.client.check_token():
            self.expiry = 0
        if time.time() < self.expiry - 300:
            return
        identity = boto3.client("cognito-identity", region_name=AWS_REGION)
        logins = {f"{AWS_COGNITO_ENDPOINT}/{AWS_USER_POOL_ID}": self.client.id_token}
        ident = identity.get_id(IdentityPoolId=AWS_IDENTITY_POOL_ID, Logins=logins)
        creds = identity.get_credentials_for_identity(
            IdentityId=ident["IdentityId"], Logins=logins)["Credentials"]
        self.auth = AWS4Auth(creds["AccessKeyId"], creds["SecretKey"], AWS_REGION,
                             "execute-api", session_token=creds["SessionToken"])
        self.expiry = creds["Expiration"].timestamp()

    def _request(self, method, path, body=None):
        try:
            self._credentials()
            response = requests.request(
                method, PENTAIR_ENDPOINT + path, auth=self.auth,
                headers={"x-amz-id-token": self.client.id_token,
                         "user-agent": "aws-amplify/4.3.10 react-native",
                         "content-type": "application/json; charset=UTF-8"},
                json=body, timeout=(5, 15), allow_redirects=False,
            )
            if response.status_code == 401:
                raise AuthExpired
            if not 200 <= response.status_code < 300:
                raise CloudError
            return response.json()
        except Exception as err:
            self.expiry = 0
            if isinstance(err, AuthExpired) or _auth_error(err):
                raise AuthExpired from None
            raise CloudError from None

    def poll(self):
        if not self.devices:
            rows = self._request("GET", PENTAIR_DEVICES_PATH)["data"]
            self.devices = {
                r["deviceId"]: r["productInfo"]["nickName"] for r in rows
                if r["deviceType"] == "IF31" and r["status"] == "ACTIVE"
            }
        if not self.devices:
            raise CloudError
        rows = self._request("POST", PENTAIR_DEVICES_2_PATH,
                             {"deviceIds": list(self.devices)})["response"]["data"]
        return {r["deviceId"]: parse_status(self.devices[r["deviceId"]], r)
                for r in rows if r.get("deviceId") in self.devices}

    def command(self, device_id, program, start):
        """Select a program directly. Never issue an intervening stop or retry writes."""
        if device_id not in self.devices or program not in range(1, 9):
            raise CloudError
        path = PENTAIR_DEVICE_SERVICE_PATH + quote(device_id, safe="")
        for key, value in ((f"zp{program}e10", "3" if start else "2"),
                           ("p2", "99" if start else str(program - 1))):
            reply = self._request("PUT", path, {"payload": {key: value}})
            if not isinstance(reply, dict) or (reply.get("data") or {}).get("code") != "set_device_success":
                raise CloudError
