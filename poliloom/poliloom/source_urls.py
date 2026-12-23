"""Document identity for reference discovery."""

from ipaddress import ip_address

from pydantic import AnyHttpUrl, ValidationError


def document_url(href: str | None) -> str | None:
    """Normalize an absolute web link and drop its in-document fragment."""
    if not href or href.startswith("#"):
        return None
    try:
        url = AnyHttpUrl(href)
    except ValidationError:
        return None
    if url.username or url.password:
        return None

    # Reject local literals. DNS resolution and redirects happen in the browser,
    # which must itself be isolated from private networks.
    host = url.host.rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        return None
    try:
        address = ip_address(host.strip("[]"))
    except ValueError:
        pass  # Domain name
    else:
        if not address.is_global or address.is_multicast:
            return None
    return str(url).partition("#")[0]
