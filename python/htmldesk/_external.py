"""Links and images that lead outside the app (the ``allow_external_links`` flag).

htmldesk never loads anything from outside by itself. An element (or any element above it) that has the
attribute ``allow_external_links`` lets its content ask for it, always with the user's consent:

* a link ``http:``, ``https:`` or ``mailto:`` opens a confirmation dialog that shows the real address; if
  the user agrees it opens in the desktop's default program (``Window.open_external``);
* a link or image whose address is in the trusted domains (:func:`is_trusted_url`) skips the question
  (a link opens at once, an image is loaded without the button);
* an external ``<img>`` is not loaded. A warning icon with the address and a "Load image" button takes its
  place; the button downloads the picture (``fetch_image``) and shows it.

Without the flag, external links do nothing and external images stay empty.
"""

import asyncio
import base64
import html as _html
import re
import urllib.parse
import urllib.request

from . import _app

NO_NAVIGATION = "no_navigation"
FLAG = "allow_external_links"
SCHEMES = ("http", "https", "mailto")
MAX_IMAGE_BYTES = 8 * 1024 * 1024
TIMEOUT = 15

WARNING_ICON = (
    '<svg class="htmldesk-ext-icon" viewBox="0 0 24 24" width="18" height="18" xmlns="http://www.w3.org/2000/svg">'
    '<path fill="currentColor" fill-rule="evenodd" d="%s"/></svg>'
) % """M 23 21 L 12 2.5 L 1 21 Z M 10.9 9 L 13.1 9 L 12.7 15.5 L 11.3 15.5 Z M 12 16.6 A 1.3 1.3 0 0 1 13.3 17.9 A 1.3 1.3 0 0 1 12 19.2 A 1.3 1.3 0 0 1 10.7 17.9 A 1.3 1.3 0 0 1 12 16.6 Z"""

#: Always trusted, any of http and https. Everything else must be https and listed.
BUILTIN_TRUSTED = ("localhost", "127.0.0.1")
_LABEL = r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?"
_DOMAIN = re.compile(rf"^(?:\*\.)?{_LABEL}(?:\.{_LABEL})*$")

_loaded: dict[str, str] = {}          # url -> data: URL of images the user allowed (small, app-wide)
_CACHE_SIZE = 32
_IMG = re.compile(r"<img\b[^>]*>", re.I)
_ATTR = re.compile(r"""([^\s=/>"']+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?""")


def _esc(text):
    return _html.escape(str(text), quote=True)


def flag_on(element, name=FLAG):
    """Whether ``element`` or the nearest ancestor that has the attribute ``name`` has it switched on
    (``name``, ``name=""``, ``name="true"``; ``"false"``, ``"0"`` and ``"no"`` switch it off)."""
    holder = element.closest(f"[{name}]")
    if holder is None:
        return False
    return (holder.get_attribute(name) or "").strip().lower() not in ("false", "0", "no")


def external_url(href):
    """The address to open for a link ``href`` that leads outside the app, else ``None``."""
    href = (href or "").strip()
    if href.startswith("//"):
        href = "https:" + href
    found = re.match(r"^([a-z][a-z0-9+.-]*):", href, re.I)
    if found and found.group(1).lower() in SCHEMES:
        return href
    return None


def normalize_domain(text):
    """The canonical form of a domain entry (lower case, no scheme, path or port), e.g. ``"Example.COM"`` or
    ``"https://example.com/a"`` -> ``"example.com"``; ``"*.example.com"`` stays a wildcard for subdomains.
    Raises ``ValueError`` when it is not a domain name."""
    raw = str(text).strip()
    if "://" in raw:
        raw = urllib.parse.urlsplit(raw).netloc
    raw = raw.split("/", 1)[0].split("?", 1)[0]
    if "@" in raw:
        raise ValueError(f"not a domain: {text!r}")
    raw = re.sub(r":\d+$", "", raw).lower().rstrip(".")
    wildcard = raw.startswith("*.")
    try:
        ascii_name = (raw[2:] if wildcard else raw).encode("idna").decode("ascii")
    except UnicodeError:
        raise ValueError(f"not a domain: {text!r}") from None
    name = ("*." if wildcard else "") + ascii_name
    if not name or not _DOMAIN.match(name):
        raise ValueError(f"not a domain: {text!r}")
    return name


def _setting():
    from . import _settings

    return _settings.instance


def get_trusted_domains(include_builtin=False):
    """The trusted domains you (or the user) added, as a list. ``include_builtin=True`` puts the
    always-trusted ``localhost`` and ``127.0.0.1`` in front."""
    own = list(_setting()["trusted_domains"])
    return list(BUILTIN_TRUSTED) + own if include_builtin else own


def set_trusted_domains(domains):
    """Replace the list (saved with the settings). Invalid entries raise ``ValueError`` and change nothing;
    the built-in ones need not be listed."""
    clean = []
    for entry in domains:
        name = normalize_domain(entry)
        if name not in BUILTIN_TRUSTED and name not in clean:
            clean.append(name)
    _setting()["trusted_domains"] = clean


def add_trusted_domain(domain):
    """Trust a domain (``"example.com"`` for that host only, ``"*.example.com"`` for its subdomains).
    Returns the stored form. Other than ``localhost`` it is trusted for ``https`` addresses only."""
    name = normalize_domain(domain)
    current = get_trusted_domains()
    if name not in BUILTIN_TRUSTED and name not in current:
        set_trusted_domains(current + [name])
    return name


def remove_trusted_domain(domain):
    """Stop trusting a domain; ``True`` if it was in the list. The built-in ones cannot be removed."""
    name = normalize_domain(domain)
    current = get_trusted_domains()
    if name not in current:
        return False
    set_trusted_domains([d for d in current if d != name])
    return True


def is_trusted_url(url):
    """Whether ``url`` points at a trusted domain: ``localhost`` / ``127.0.0.1`` over http or https, any
    listed domain over https only. Addresses with user info, backslashes or blanks are never trusted."""
    url = str(url or "").strip()
    if not url or re.search(r"[\\\s\x00-\x1f]", url):
        return False
    try:
        parts = urllib.parse.urlsplit(url)
        host = (parts.hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    if not host or "@" in parts.netloc:
        return False
    scheme = parts.scheme.lower()
    if host in BUILTIN_TRUSTED:
        return scheme in ("http", "https")
    if scheme != "https":
        return False
    for entry in get_trusted_domains():
        if entry == host or (entry.startswith("*.") and host.endswith(entry[1:])):
            return True
    return False


def _attrs(tag):
    out = {}
    for found in _ATTR.finditer(tag[4:-1]):
        value = next((g for g in found.groups()[1:] if g is not None), "")
        out.setdefault(found.group(1).lower(), _html.unescape(value))
    return out


def _placeholder(url, alt):
    cached = _loaded.get(url)
    auto = "" if cached or not is_trusted_url(url) else ' data-auto="1"'
    if cached:
        return (f'<span class="htmldesk-ext-img loaded" data-src="{_esc(url)}" data-alt="{_esc(alt)}">'
                f'<img src="{_esc(cached)}" alt="{_esc(alt)}" title="{_esc(url)}"></span>')
    return (f'<span class="htmldesk-ext-img" data-src="{_esc(url)}" data-alt="{_esc(alt)}"{auto}>'
            f'{WARNING_ICON}<span class="htmldesk-ext-text"><b>External image</b> <code>{_esc(url)}</code></span>'
            f'<button class="htmldesk-ext-load" type="button">Load image</button></span>')


def guard_images(html):
    """Replace every ``<img src="http(s)://...">`` of an HTML fragment by the warning placeholder
    (or by the picture itself when the user has already allowed that address)."""
    def swap(match):
        attrs = _attrs(match.group(0))
        src = (attrs.get("src") or "").strip()
        if src.startswith("//"):
            src = "https:" + src
        if not re.match(r"^https?://", src, re.I):
            return match.group(0)
        return _placeholder(src, attrs.get("alt", ""))

    return _IMG.sub(swap, html)


_VOID = "area|base|br|col|embed|hr|img|input|link|meta|param|source|track|wbr"
_SELF_CLOSED = re.compile(rf"<(?!(?:{_VOID})\b)([a-zA-Z][a-zA-Z0-9-]*)((?:\s[^<>]*?)?)\s*/>")


def reopen(html):
    """The engine writes empty elements as ``<a .../>``; an HTML parser reads that as an open tag and
    swallows what follows. Turn them back into ``<a ...></a>`` (void elements stay as they are)."""
    return _SELF_CLOSED.sub(lambda m: f"<{m.group(1)}{m.group(2)}></{m.group(1)}>", html)


def rendered(element):
    """Called by the engine after ``element.set_markdown()``: guard the images of flagged elements."""
    if not flag_on(element):
        return
    html = element.inner_html
    guarded = guard_images(html)
    if guarded != html:
        element.inner_html = reopen(guarded)
    autoload(element)


def autoload(root):
    """Start loading the images of trusted domains that sit under ``root`` (they need no button)."""
    from . import _aio

    for holder in root.query_selector_all(".htmldesk-ext-img[data-auto]"):
        holder.remove_attribute("data-auto")
        if flag_on(holder) and is_trusted_url(holder.get_attribute("data-src")):
            _aio.spawn(load_into(holder))


def _fetch(url):
    if _app.headless:
        raise ValueError("outside addresses are not loaded in headless mode")
    request = urllib.request.Request(url, headers={"User-Agent": "htmldesk"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        kind = (response.headers.get_content_type() or "").lower()
        data = response.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError(f"the image is larger than {MAX_IMAGE_BYTES // (1024 * 1024)} MB")
    if not kind.startswith("image/"):
        raise ValueError(f"not an image ({kind or 'unknown type'})")
    return f"data:{kind};base64,{base64.b64encode(data).decode('ascii')}"


async def fetch_image(url):
    """Download an image (http or https only, at most 8 MB) and return it as a ``data:`` URL.
    Raises ``ValueError`` or ``OSError`` when that is not possible."""
    if not re.match(r"^https?://", url, re.I):
        raise ValueError("only http and https images can be loaded")
    data = await asyncio.get_running_loop().run_in_executor(None, _fetch, url)
    _loaded[url] = data
    while len(_loaded) > _CACHE_SIZE:
        _loaded.pop(next(iter(_loaded)))
    return data


async def load_into(placeholder):
    """The "Load image" button was pressed: download the picture and show it in place of the warning."""
    try:
        await _load_into(placeholder)
    except RuntimeError as error:
        # the page was rendered again meanwhile (a live preview, say): there is nothing left to show it in
        if "removed from the document" not in str(error):
            raise


async def _load_into(placeholder):
    url = placeholder.get_attribute("data-src") or ""
    alt = placeholder.get_attribute("data-alt") or ""
    button = placeholder.query_selector("button.htmldesk-ext-load")
    if button is not None:
        button.disabled = True
        button.inner_text = "Loading..."
    try:
        data = await fetch_image(url)
    except (ValueError, OSError) as error:
        text = placeholder.query_selector(".htmldesk-ext-text")
        if text is not None:
            text.inner_html = f"<b>Could not load</b> <code>{_esc(url)}</code> ({_esc(error)})"
        if button is not None:
            button.disabled = False
            button.inner_text = "Try again"
        return
    placeholder.class_list.add("loaded")
    placeholder.inner_html = f'<img src="{_esc(data)}" alt="{_esc(alt)}" title="{_esc(url)}">'
