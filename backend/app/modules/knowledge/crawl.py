"""CrawlService (Phase 6 §9.1) — bounded web crawl with robots.txt + rate limit.

Fetches pages within a `WEBSITE` source's scope (BFS from `source.url`, bounded
by `crawl_config.max_pages`/`depth`, defaults 25 / 2). Per host:

- fetches `robots.txt` first and honors per-path Disallow rules (TOOL-11),
- rate-limits requests (default 1 request per 2s, configurable),
- caps response size (2 MB/page) and accepts only `text/html`.

Each fetched page becomes a `knowledge_documents` row (document_type='URL',
ingestion_status='PENDING') and is ingested via the SAME `IngestionService`
pipeline as uploads — there is exactly one parse/clean/chunk/embed path (§9).
Per-page failure marks that document FAILED; the crawl continues and never
fails the source (§21). A re-crawl upserts pages whose content hash changed
and re-indexes only those.

`_Fetcher` is injectable so tests exercise the full crawl logic with a fake
client (no network); production uses `urllib` behind a timeout.
"""

from __future__ import annotations

import hashlib
import ipaddress
import socket
import time
import urllib.request
from collections import deque
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlparse

from sqlalchemy.orm import Session

from app.models.base import utcnow
from app.models.constants import MAX_CRAWL_DEPTH, MAX_CRAWL_PAGES
from app.models.knowledge import KnowledgeDocument
from app.modules.audit import events
from app.modules.audit.service import record_audit
from app.modules.knowledge.errors import CrawlError, EmptyContentError, ParseError
from app.modules.knowledge.ingestion import IngestionService
from app.modules.knowledge.parsers import parse_document
from app.modules.knowledge.repositories import DocumentRepository, SourceRepository
from config.logging import get_logger

logger = get_logger(__name__)

_PAGE_SIZE_CAP = 2 * 1024 * 1024  # 2 MB per page
_USER_AGENT = "MahaKnowledgeBot/1.0 (+phase6 knowledge crawl)"
# Crawler must NEVER be autonomous web research (P6-R1/P6-R2): these are hard
# ceilings, not client-tunable. A WEBSITE source config cannot lift them.
_MIN_RATE_LIMIT_SECONDS = 0.5
# Loopback, RFC1918, CGNAT, link-local (incl. cloud metadata 169.254.169.254),
# documentation, multicast and reserved ranges — never reachable by the crawler.
_PRIVATE_NETS = [
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("192.0.0.0/24"),
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("240.0.0.0/4"),
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("::/128"),
]
_PRIVATE_HOSTNAME_SUFFIXES = (".local", ".internal", ".localhost", ".lan", ".home")


def _host_is_private(host: str) -> bool:
    """True for literal private IPs, broadcast hostnames or loopback names."""
    stripped = host.strip().strip("[]")  # strip IPv6 brackets
    if stripped.lower() in ("localhost",):
        return True
    lowered = stripped.lower()
    if lowered.endswith(_PRIVATE_HOSTNAME_SUFFIXES):
        return True
    try:
        address = ipaddress.ip_address(stripped)
    except ValueError:
        return False  # a plain hostname — resolved separately at fetch time
    return any(address in network for network in _PRIVATE_NETS)


def _ip_is_private(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return any(address in network for network in _PRIVATE_NETS)


def _resolved_hosts_are_public(host: str) -> bool:
    """An all-addresses check on DNS: every A/AAAA record must be public."""
    try:
        infos = socket.getaddrinfo(
            host, None, family=socket.AF_UNSPEC, type=socket.SOCK_STREAM
        )
    except socket.gaierror:
        return False
    if not infos:
        return False
    return all(
        _ip_is_private(ipaddress.ip_address(info[4][0])) is False for info in infos
    )


def _assert_safe_url(url: str) -> None:
    """Reject non-http(s) schemes and targets bound to private/loopback space.

    Static check (no DNS) so it is safe to call from the crawler loop and the
    fake-fetcher test path; DNS resolution of plain hostnames happens in the
    real `_Fetcher` before any request (SSRF / cloud-metadata protection).
    """
    parsed = urlparse(url)
    if parsed.scheme.lower() not in ("http", "https"):
        raise CrawlError(
            "Crawl target must use http:// or https://", code="ERR_CRAWL_SCHEME"
        )
    host = parsed.hostname or ""
    if not host:
        raise CrawlError("Crawl target has no host", code="ERR_CRAWL_HOST")
    if _host_is_private(host):
        raise CrawlError(
            "Crawl target resolves to a private/loopback address",
            code="ERR_CRAWL_PRIVATE",
        )


@dataclass
class FetchResult:
    """A fetched page (raw bytes + final URL + content type)."""

    url: str
    data: bytes
    content_type: str | None


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block redirects toward private/loopback targets (redirect-SSRF)."""

    def redirect_request(
        self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> Any:
        try:
            _assert_safe_url(newurl)
        except CrawlError:
            raise CrawlError(
                "Redirect target is not a public http(s) URL",
                code="ERR_CRAWL_PRIVATE",
            ) from None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _Fetcher:
    """Real network fetcher (robots.txt + page GET with timeout + size cap
    + SSRF boundary: private/loopback/cloud-metadata targets are rejected
    both statically and after DNS resolution; every redirect hop is re-checked)."""

    def __init__(self, user_agent: str = _USER_AGENT) -> None:
        self._user_agent = user_agent
        self.requests: list[str] = []
        self._opener = urllib.request.build_opener(_SafeRedirectHandler())

    def _headers(self) -> dict[str, str]:
        return {"User-Agent": self._user_agent, "Accept": "text/html,application/xhtml+xml"}

    def get(self, url: str) -> FetchResult:
        _assert_safe_url(url)
        host = (urlparse(url).hostname or "").strip("[]")
        if host and not _resolved_hosts_are_public(host):
            raise CrawlError(
                "Crawl target resolves to a private/loopback address",
                code="ERR_CRAWL_PRIVATE",
            )
        self.requests.append(url)
        request = urllib.request.Request(url, headers=self._headers())
        with self._opener.open(request, timeout=10) as response:  # noqa: S310
            content_type = response.headers.get("Content-Type", "")
            if "text/html" not in content_type.lower():
                raise CrawlError(f"Not HTML: {content_type}", code="ERR_CRAWL_NOT_HTML")
            data = response.read(_PAGE_SIZE_CAP + 1)
            if len(data) > _PAGE_SIZE_CAP:
                raise CrawlError("Response exceeded page size cap", code="ERR_CRAWL_TOO_LARGE")
            return FetchResult(url=url, data=data, content_type=content_type)


class _FakeFetcher:
    """Deterministic in-memory fetcher for tests/local — no network."""

    def __init__(
        self,
        pages: dict[str, tuple[str, str]],
        robots: str = "User-agent: *\nAllow: /",
    ) -> None:
        self.pages: dict[str, tuple[str, str]] = pages  # url -> (html, content_type)
        self.robots = robots
        self.requests: list[str] = []

    def get(self, url: str) -> FetchResult:
        self.requests.append(url)
        if url.rstrip("/").endswith("/robots.txt"):
            return FetchResult(url=url, data=self.robots.encode("utf-8"), content_type="text/plain")
        html, content_type = self.pages.get(url, ("", "text/html"))
        if not html:
            raise CrawlError("404", code="ERR_CRAWL_NOT_FOUND")
        return FetchResult(url=url, data=html.encode("utf-8"), content_type=content_type)


class _RobotsPolicy:
    """Minimal robots.txt Disallow matcher (Wildcard + path prefix)."""

    def __init__(self, body: str) -> None:
        self._rules: list[tuple[str, bool]] = []
        group_applies = True
        for raw_line in (body or "").splitlines():
            line = raw_line.split("#", 1)[0].strip()
            if not line or ":" not in line:
                continue
            field, _, value = line.partition(":")
            field, value = field.strip().lower(), value.strip()
            if field == "user-agent":
                group_applies = "*" in value or "maha" in value.lower()
            elif field == "disallow" and group_applies and value:
                if value == "/":
                    self._rules.append(("*", True))  # block the whole host
                else:
                    self._rules.append((value, False))

    def allowed(self, path: str) -> bool:
        for rule_path, block_all in self._rules:
            if block_all:
                return False
            if path == rule_path or path.startswith(rule_path):
                return False
        return True


class CrawlService:
    """Bounded, rate-limited, robots-honoring crawl for one WEBSITE source."""

    def __init__(
        self,
        db: Session,
        organization_id: int,
        *,
        fetcher: _Fetcher | None = None,
        ingest: IngestionService | None = None,
        rate_limit_seconds: float = 0.0,
    ) -> None:
        self._db = db
        self._organization_id = organization_id
        self._fetcher: Any = fetcher or _Fetcher()
        self._ingest = ingest or IngestionService(db, organization_id)
        self._sources = SourceRepository(db, organization_id)
        self._documents = DocumentRepository(db, organization_id)
        # Tests inject 0 to avoid sleeping; production uses per-source config.
        self._default_rate_limit = rate_limit_seconds

    def crawl(self, source_id: int, *, user_id: int | None = None) -> dict[str, int]:
        """Run the crawl; returns {fetched, ready, failed} counters (§9.1)."""
        source = self._sources.get_or_404(source_id)
        if source.source_type != "WEBSITE" or not source.url:
            raise CrawlError("Source is not a crawlable WEBSITE", code="ERR_CRAWL_SOURCE")
        _assert_safe_url(source.url)

        config = source.crawl_config or {}
        # Hard caps (P6-R1/§9.1): the source config may OPT DOWN below these,
        # never lift them — the crawler must not become autonomous web research.
        max_pages = max(
            1, min(int(config.get("max_pages", MAX_CRAWL_PAGES)), MAX_CRAWL_PAGES)
        )
        max_depth = max(
            0, min(int(config.get("depth", MAX_CRAWL_DEPTH)), MAX_CRAWL_DEPTH)
        )
        config_rate = config.get("rate_limit_seconds")
        if config_rate is not None:
            rate_limit = float(config_rate)
        elif self._default_rate_limit:
            rate_limit = float(self._default_rate_limit)
        else:
            rate_limit = 2.0
        # The real network path is never allowed to hammer a host: floor the
        # delay. (Tests use the injectable fake fetcher where 0 keeps them fast.)
        if isinstance(self._fetcher, _Fetcher):
            rate_limit = max(rate_limit, _MIN_RATE_LIMIT_SECONDS)
        start_parsed = urlparse(source.url)
        origin = f"{start_parsed.scheme}://{start_parsed.netloc}"

        robots = self._robots(origin)
        policy = _RobotsPolicy(robots)

        visited: set[str] = set()
        queue: deque[tuple[str, int]] = deque([(source.url, 0)])
        fetched = ready = failed = 0
        while queue and fetched < max_pages:
            url, depth = queue.popleft()
            parsed = urlparse(url)
            if parsed.netloc != start_parsed.netloc or url in visited:
                continue  # never leave the source host
            visited.add(url)
            if not policy.allowed(parsed.path or "/"):
                continue
            try:
                if rate_limit:
                    time.sleep(rate_limit)  # rate limit (default 1 req / 2s)
                page = self._fetcher.get(url)
            except CrawlError as exc:
                failed += 1
                logger.info(
                    "knowledge.crawl.page_fetched_failed",
                    extra={"url": url, "error_code": exc.code},
                )
                continue
            fetched += 1
            try:
                document = self._upsert_page(
                    source_id=source.id, url=url, data=page.data
                )
            except (ParseError, EmptyContentError) as exc:
                failed += 1
                logger.info(
                    "knowledge.crawl.page_parse_failed",
                    extra={"url": url, "error_code": exc.code},
                )
                continue
            if document == "unchanged":
                ready += 1
                continue
            # Single-pass PENDING -> PROCESSING -> READY (same pipeline as uploads).
            self._ingest.ingest_document(document.id, user_id=user_id)
            fresh = self._documents.get(document.id)
            if fresh is not None and fresh.ingestion_status == "READY":
                ready += 1
            else:
                failed += 1
            if depth < max_depth:
                for child in self._links(page.data, url):
                    if child not in visited:
                        queue.append((child, depth + 1))

        source.last_ingested_at = utcnow()
        self._db.commit()
        record_audit(
            self._db,
            action=events.KNOWLEDGE_CRAWL_COMPLETED,
            resource_type="knowledge_source",
            resource_id=str(source_id),
            organization_id=self._organization_id,
            user_id=user_id,
            details={
                "actor": "worker",
                "fetched": fetched,
                "ready": ready,
                "failed": failed,
                "max_pages": max_pages,
                "depth": max_depth,
            },
        )
        self._db.commit()
        return {"fetched": fetched, "ready": ready, "failed": failed}

    def _robots(self, origin: str) -> str:
        """Fetch robots.txt for the origin (defensive: any failure = allow all)."""
        try:
            robots = self._fetcher.get(f"{origin}/robots.txt")
            return (robots.data or b"").decode("utf-8", errors="replace")
        except CrawlError:
            return ""

    def _upsert_page(self, *, source_id: int, url: str, data: bytes) -> Any:
        """Create-or-reuse the document row for a page; content-hash change
        triggers re-ingestion. Returns the row (or 'unchanged')."""
        parsed = parse_document(data, "HTML")  # crawl pages are always HTML
        parsed.require_content()
        content_hash = hashlib.sha256(data).hexdigest()
        path = urlparse(url).path or "/"

        document = (
            self._db.query(KnowledgeDocument)
            .filter(
                KnowledgeDocument.organization_id == self._organization_id,
                KnowledgeDocument.source_id == source_id,
                KnowledgeDocument.path == path,
            )
            .one_or_none()
        )
        if document is None:
            document = KnowledgeDocument(
                organization_id=self._organization_id,
                source_id=source_id,
                document_type="URL",
                title=parsed.title or url,
                path=path,
                ingestion_status="PENDING",
                version=1,
                content_text=parsed.text,
                content_hash=content_hash,
                source_url=url,
            )
            self._db.add(document)
            self._db.commit()
            self._db.refresh(document)
            record_audit(
                self._db,
                action=events.KNOWLEDGE_DOCUMENT_CREATED,
                resource_type="knowledge_document",
                resource_id=str(document.id),
                organization_id=self._organization_id,
                user_id=None,
                details={
                    "actor": "worker",
                    "source_id": source_id,
                    "via": "crawl",
                    "url": url,
                },
            )
            return document
        # Re-crawl: only changed pages are re-indexed (§9.1 content_hash diff).
        if document.content_hash == content_hash:
            self._db.rollback()
            return "unchanged"
        document.content_text = parsed.text
        document.content_hash = content_hash
        document.ingestion_status = "PENDING"
        document.ingestion_error = None
        document.source_url = url
        self._db.commit()
        self._db.refresh(document)
        return document

    @staticmethod
    def _links(data: bytes, base_url: str) -> list[str]:
        """Resolve in-page hrefs to absolute URLs (same-origin crawling)."""
        links: list[str] = []
        try:
            from bs4 import BeautifulSoup

            soup = BeautifulSoup(data, "lxml")
            for anchor in soup.find_all("a", href=True):
                raw_href = anchor.get("href")
                if not isinstance(raw_href, str):
                    continue
                href = raw_href.strip()
                if not href or href.startswith(("#", "javascript:", "mailto:")):
                    continue
                absolute = urljoin(base_url, href)
                if urlparse(absolute).scheme in ("http", "https"):
                    links.append(absolute)
        except Exception:  # noqa: BLE001 - link discovery must never crash the crawl
            return links
        return links


__all__ = ["CrawlService", "_FakeFetcher"]
