"""Allowlisted diagnostics for Wikibase CAPTCHA rejections, never challenge data."""

import asyncio

import httpx2

from .. import USER_AGENT

_UNKNOWN = "identity_match=unknown edit=unknown skipcaptcha=unknown"

# ConfirmEdit's HCaptcha::addCaptchaAPI. In particular, missing-token refers
# to an hCaptcha token, not to the OAuth bearer used for the edit.
_HCAPTCHA_ERRORS = (
    "missing-token",
    "forceshowcaptcha",
    "http",
    "json",
    "hcaptcha-api",
    "sitekey-mismatch",
)


def captcha_details(body: dict) -> str:
    context = body.get("context")
    captcha = context.get("captcha") if isinstance(context, dict) else None
    if not isinstance(captcha, dict):
        captcha = {}
    kind = "hcaptcha" if captcha.get("type") == "hcaptcha" else "unknown"
    error = captcha.get("error")
    if error not in _HCAPTCHA_ERRORS:
        error = "unknown"
    return f"captcha_type={kind} captcha_error={error}"


async def reviewer_permissions(
    api_root: str, jwt_token: str, reviewer: str | None
) -> str:
    """Check the write bearer against the saved decision, not a public user lookup."""
    api_root = api_root.rstrip("/")
    if not reviewer or not api_root.endswith("/rest.php/wikibase/v1"):
        return _UNKNOWN
    url = api_root.removesuffix("/rest.php/wikibase/v1") + "/api.php"
    try:
        # A fresh client avoids cookies from the failed write. Bound the total
        # delay and never follow a redirect with the reviewer's credentials.
        async with asyncio.timeout(3), httpx2.AsyncClient() as client:
            response = await client.get(
                url,
                headers={
                    "Authorization": f"Bearer {jwt_token}",
                    "User-Agent": USER_AGENT,
                },
                params={
                    "action": "query",
                    "meta": "userinfo",
                    "uiprop": "rights|centralids",
                    "assert": "user",
                    "format": "json",
                    "formatversion": "2",
                },
                follow_redirects=False,
            )
        if response.status_code != 200:
            return _UNKNOWN
        body = response.json()
    except (TimeoutError, httpx2.HTTPError, ValueError, RecursionError):
        return _UNKNOWN
    return _permission_details(body, reviewer)


def _permission_details(body: object, reviewer: str) -> str:
    # Action API errors can arrive with HTTP 200.
    if not isinstance(body, dict) or "error" in body:
        return _UNKNOWN
    try:
        user = body["query"]["userinfo"]
        local_id = user["id"]
        central_id = user["centralids"]["CentralAuth"]
        attached = user["attachedlocal"]["CentralAuth"]
    except (KeyError, TypeError):
        return _UNKNOWN

    # Never attribute another account's rights to the reviewer.
    if (
        "anon" in user
        or type(local_id) is not int
        or local_id <= 0
        or type(central_id) is not int
        or central_id <= 0
        or attached is not True
    ):
        return _UNKNOWN
    if str(central_id) != reviewer:
        return "identity_match=false edit=unknown skipcaptcha=unknown"
    rights = user.get("rights")
    if not isinstance(rights, list) or not all(isinstance(r, str) for r in rights):
        return "identity_match=true edit=unknown skipcaptcha=unknown"
    edit = "true" if "edit" in rights else "false"
    skip = "true" if "skipcaptcha" in rights else "false"
    return f"identity_match=true edit={edit} skipcaptcha={skip}"
