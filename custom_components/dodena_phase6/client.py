"""Client for the phase6 web app's read-only family and report APIs."""

import json
import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, urljoin, urlsplit
from uuid import uuid4

from aiohttp import ClientError, ClientSession, ClientTimeout
from yarl import URL

APP = "https://lernen.phase-6.de"
SESSION = "https://session.phase-6.de"
KEYCLOAK = "https://keycloak.phase-6.de"
WEB_APP = f"{APP}/v2/"
COOKIE = "JOSSO_SESSIONID"
REDIRECT_CODES = {301, 302, 303, 307, 308}


class Phase6Error(Exception):
    """The service could not provide a usable response."""


class AuthenticationError(Phase6Error):
    """The account requires authentication or a different login method."""


class ReportUnavailable(Phase6Error):
    """The account cannot read a specific report."""


class _SessionExpired(Phase6Error):
    """The active session can no longer read account data."""


def _decode_reply(content_type: str, text: str) -> dict:
    if content_type != "application/json":
        raise Phase6Error("Unexpected content type from phase6")
    try:
        data = json.loads(text)
    except ValueError:
        raise Phase6Error("Invalid JSON from phase6") from None
    if not isinstance(data, dict) or type(data.get("httpCode")) is not int:
        raise Phase6Error("Invalid response from phase6")
    return data


class LoginForm(HTMLParser):
    """Find the credential form and preserve its hidden fields."""

    def __init__(self) -> None:
        super().__init__()
        self._action: str | None = None
        self._fields: set[str] = set()
        self._hidden: dict[str, str] = {}
        self.action: str | None = None
        self.hidden: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "form":
            self._action = attributes.get("action")
            self._fields = set()
            self._hidden = {}
        elif tag == "input" and self._action and (name := attributes.get("name")):
            self._fields.add(name)
            if attributes.get("type") == "hidden":
                self._hidden[name] = attributes.get("value") or ""

    def handle_endtag(self, tag: str) -> None:
        if tag == "form":
            if self._action and {"username", "password"} <= self._fields:
                self.action = self._action
                self.hidden = self._hidden
            self._action = None


def _validate_login_url(url: str, *, submit: bool = False) -> None:
    try:
        parts = urlsplit(url)
    except ValueError:
        raise Phase6Error("Invalid address in the phase6 sign-in flow") from None
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
    ):
        raise Phase6Error("Unexpected address in the phase6 sign-in flow")
    host = parts.netloc
    path = parts.path
    if submit:
        if host == "keycloak.phase-6.de" and re.fullmatch(
            r"/realms/[^/]+/login-actions/authenticate", path
        ):
            return
    elif (
        (host == "keycloak.phase-6.de" and path.startswith("/realms/"))
        or (
            host == "session.phase-6.de"
            and path in {"/session/oauth/authorize", "/session/oauth/callback"}
        )
        or (host == "lernen.phase-6.de" and path == "/v2/")
    ):
        return
    raise Phase6Error("Unexpected address in the phase6 sign-in flow")


class Phase6Client:
    """Maintain an isolated browser-style session for a single account."""

    def __init__(self, session: ClientSession, username: str, password: str) -> None:
        self._session = session
        self._username = username
        self._password = password
        self._client_id = str(uuid4())
        self._auth_headers: dict[str, str] = {}

    async def _request(
        self, method: str, url: str, **kwargs
    ) -> tuple[int, str, str, str]:
        try:
            async with self._session.request(
                method,
                url,
                allow_redirects=False,
                timeout=ClientTimeout(total=20),
                **kwargs,
            ) as response:
                return (
                    response.status,
                    response.headers.get("Location", ""),
                    response.content_type,
                    await response.text(),
                )
        except (ClientError, TimeoutError, UnicodeError, ValueError):
            raise Phase6Error("Could not communicate with phase6") from None

    def _has_cookie(self) -> bool:
        return COOKIE in self._session.cookie_jar.filter_cookies(URL(APP))

    async def _login(self) -> None:
        self._session.cookie_jar.clear()
        self._auth_headers.clear()
        url = str(
            URL(f"{SESSION}/session/oauth/authorize").with_query(redirectUri=WEB_APP)
        )
        credentials: dict[str, str] | None = None
        submitted = False
        form_url = ""

        for _ in range(10):
            _validate_login_url(url, submit=credentials is not None)
            if urlsplit(url).netloc == "lernen.phase-6.de":
                if not self._has_cookie():
                    raise AuthenticationError("phase6 did not establish a session")
                await self._set_session_headers(url)
                return

            if credentials is None:
                status, location, _, body = await self._request("GET", url)
            else:
                status, location, _, body = await self._request(
                    "POST",
                    url,
                    data=credentials,
                    headers={"Origin": KEYCLOAK, "Referer": form_url},
                )
                credentials = None
                submitted = True
                if status in {307, 308}:
                    raise Phase6Error("Unexpected redirect after phase6 sign-in")

            if status in REDIRECT_CODES and location:
                try:
                    url = urljoin(url, location)
                except ValueError:
                    raise Phase6Error(
                        "Invalid redirect during phase6 sign-in"
                    ) from None
                continue
            if status in {401, 403}:
                raise AuthenticationError("phase6 rejected the sign-in")
            if status != 200:
                raise Phase6Error("The phase6 sign-in service is unavailable")
            if urlsplit(url).netloc != "keycloak.phase-6.de":
                raise Phase6Error("Unexpected response from the phase6 sign-in service")

            form = LoginForm()
            form.feed(body)
            if submitted or not form.action:
                raise AuthenticationError(
                    "phase6 sign-in was rejected or requires interaction"
                )
            form_url = url
            try:
                url = urljoin(url, form.action)
            except ValueError:
                raise Phase6Error("Invalid phase6 sign-in form") from None
            credentials = {
                **form.hidden,
                "username": self._username,
                "password": self._password,
            }

        raise Phase6Error("Too many redirects during phase6 sign-in")

    async def _set_session_headers(self, callback_url: str) -> None:
        ids = parse_qs(urlsplit(callback_url).query).get("session-id", [])
        if len(ids) != 1:
            raise AuthenticationError("phase6 did not return a session identifier")
        status, _, content_type, text = await self._request(
            "GET",
            f"{SESSION}/session/user-info",
            params={"sessionId": ids[0]},
            headers={"Origin": APP, "Referer": WEB_APP},
        )
        if status in {401, 403}:
            raise AuthenticationError("phase6 rejected the new session")
        if status != 200:
            raise Phase6Error("The phase6 session service is unavailable")
        envelope = _decode_reply(content_type, text)
        if envelope.get("httpCode") in {401, 403}:
            raise AuthenticationError("phase6 rejected the new session")
        result = envelope.get("replyContent")
        if envelope.get("httpCode") != 200 or not isinstance(result, dict):
            raise Phase6Error("Invalid response from the phase6 session service")
        name, token = result.get("email"), result.get("p6pSessionToken")
        client_id = result.get("clientId") or self._client_id
        if not all(
            isinstance(value, str)
            and value
            and not any(char in value for char in "\r\n")
            for value in (name, token, client_id)
        ):
            raise AuthenticationError("phase6 did not return valid session details")
        self._auth_headers = {
            "X-LBTOKEN": name.lower(),
            "X-JAUTHTOKEN": token,
            "X-CLIENTID": client_id,
        }

    async def _call(
        self,
        method: str,
        route: str,
        *,
        body: dict | None = None,
    ) -> dict:
        if not self._has_cookie() or not self._auth_headers:
            await self._login()
        try:
            return await self._read_reply(method, route, body)
        except _SessionExpired:
            await self._login()
            try:
                return await self._read_reply(method, route, body)
            except _SessionExpired:
                raise AuthenticationError(
                    "phase6 did not accept the renewed session"
                ) from None

    async def _read_reply(self, method: str, route: str, body: dict | None) -> dict:
        is_report = route.startswith("report/")
        headers = {**self._auth_headers, "Referer": WEB_APP}
        if method == "POST":
            headers["Origin"] = APP
        status, location, content_type, text = await self._request(
            method, f"{APP}/server.integration/{route}", json=body, headers=headers
        )
        if status == 401 or (
            status in REDIRECT_CODES
            and (
                location.startswith((f"{SESSION}/", f"{KEYCLOAK}/"))
                or location.startswith(
                    ("/?", "/#/login", "/v2/", f"{APP}/#/login", f"{APP}/v2/")
                )
            )
        ):
            raise _SessionExpired
        if status == 403 and not is_report:
            raise _SessionExpired
        if is_report and status in {403, 404}:
            raise ReportUnavailable
        if status != 200:
            raise Phase6Error("Unexpected response from the phase6 API")
        data = _decode_reply(content_type, text)
        code = data.get("httpCode")
        if code == 401 or (code == 403 and not is_report):
            raise _SessionExpired
        if is_report and code in {403, 404}:
            raise ReportUnavailable
        result = data.get("replyContent")
        if code != 200 or not isinstance(result, dict):
            raise Phase6Error("Invalid response from the phase6 API")
        return result

    async def account_id(self) -> str:
        """Authenticate and return the stable account ID."""
        account = await self._call("GET", "jossoInfo/cached")
        if (
            not isinstance(account_id := account.get("userDnsId"), str)
            or not account_id
        ):
            raise Phase6Error("phase6 did not return an account ID")
        return account_id

    async def family(self, account_id: str) -> dict:
        """Fetch the account's families and their members."""
        self._validate_id(account_id)
        return await self._call("GET", f"{account_id}/usergroups")

    async def books(self, learner_id: str) -> dict:
        """Fetch the full collection list for one family member."""
        self._validate_id(learner_id)
        return await self._call(
            "GET", f"userSubjectsFromGroupData/{learner_id}/true/foreign"
        )

    @staticmethod
    def _validate_id(identifier: str) -> None:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", identifier):
            raise Phase6Error("Invalid account identifier from phase6")

    async def activity(self, learner_id: str, subject_id: str, owner_id: str) -> dict:
        """Fetch daily activity for a learner's collection."""
        return await self._call(
            "POST",
            "report/activity",
            body={
                "userId": learner_id,
                "subjectId": {"id": subject_id, "ownerId": owner_id},
            },
        )

    async def forecast(self, learner_id: str, subject_id: str, owner_id: str) -> dict:
        """Fetch the seven-day prediction for a learner's collection."""
        return await self._call(
            "POST",
            "report/prediction",
            body={
                "userId": learner_id,
                "subjectId": {"id": subject_id, "ownerId": owner_id},
            },
        )
