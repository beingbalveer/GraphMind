"""Import ecosystem service (FEATURE_RESEARCH §7.5).

Turns a YouTube URL, article URL, GitHub README URL or uploaded document into a
persisted, provenance-tagged workspace graph draft:

* network access is isolated behind the :class:`MediaFetcher` protocol. The
  production implementation reuses the pinned public-address transport from
  ``services.roadmap.source_fetcher`` and degrades honestly (blocked URLs,
  unreachable hosts, missing transcripts);
* uploaded documents reuse the existing bounded size/type validation and
  ``extract_reference_text`` parser;
* text is chunked with the existing :class:`ChunkingService`;
* concept extraction calls the existing ``ai_core`` provider abstraction when a
  non-mock provider is configured, with a deterministic local heading/keyword
  extractor as fallback (and default in tests);
* provenance is stored in existing JSON metadata columns — no new table or
  migration is required.
"""

from __future__ import annotations

import asyncio
import html as html_lib
import json
import math
import os
import re
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Protocol
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit, urlunsplit

import anyio
import httpcore
import httpx
import structlog
from ai_core.providers import get_provider
from ai_core.providers.mock import MockProvider
from config import get_settings
from models.workspace import ConceptModel, EdgeModel, NodeModel, Workspace, node_concepts
from services.chunking_service import ChunkingService, DocumentChunk
from services.file_service import (
    MAX_FILE_SIZE_BYTES,
    extract_reference_text,
)
from services.roadmap.source_fetcher import (
    MAX_SOURCE_BYTES,
    PinnedTransport,
    SourceFetcher,
    SourceFetchError,
    canonical_source_url,
    public_address,
    resolve_public_host,
    validate_source_url,
)
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger()

SUPPORTED_DOCUMENT_EXTENSIONS = {".pdf", ".txt", ".md", ".markdown"}
YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}
GITHUB_HOSTS = {"github.com", "www.github.com"}

Resolver = Callable[[str, int], Awaitable[list[str]]]


class ImportServiceError(ValueError):
    """Structured, retry-aware import failure."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 400,
        retryable: bool = False,
        warnings: Optional[List[str]] = None,
    ) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        self.retryable = retryable
        self.warnings = warnings or []
        super().__init__(message)


@dataclass(frozen=True)
class FetchedSource:
    kind: str
    title: str
    text: str
    canonical_url: Optional[str]
    extraction_method: str
    filename: Optional[str] = None
    warnings: tuple[str, ...] = ()


class MediaFetcher(Protocol):
    async def fetch_url(self, url: str) -> FetchedSource: ...


@dataclass(frozen=True)
class ExtractedConcept:
    name: str
    description: str
    excerpt: str = ""


class ConceptExtractor(Protocol):
    async def extract(
        self, title: str, chunks: List[DocumentChunk], source_text: str
    ) -> List[ExtractedConcept]: ...


def classify_url_kind(url: str) -> str:
    """Classify a public URL into youtube, github_readme or article."""
    parsed = urlsplit(url.strip())
    host = (parsed.hostname or "").lower()
    if host in YOUTUBE_HOSTS:
        return "youtube"
    if host in GITHUB_HOSTS:
        return "github_readme"
    return "article"


def youtube_video_id(url: str) -> Optional[str]:
    parsed = urlsplit(url.strip())
    host = (parsed.hostname or "").lower()
    if host in {"youtu.be", "www.youtu.be"}:
        candidate = parsed.path.strip("/").split("/")[0]
        return candidate or None
    if host in YOUTUBE_HOSTS:
        if parsed.path in {"/watch", "/watch/"}:
            for pair in parsed.query.split("&"):
                key, _, value = pair.partition("=")
                if key == "v" and value:
                    return value
        for prefix in ("/embed/", "/shorts/", "/live/", "/v/"):
            if parsed.path.startswith(prefix):
                candidate = parsed.path[len(prefix) :].split("/")[0]
                if candidate:
                    return candidate
    return None


async def _pinned_get(
    url: str,
    *,
    accept: str,
    resolver: Resolver = resolve_public_host,
    transport_factory: Callable[[str, str], httpx.AsyncBaseTransport] = PinnedTransport,
    timeout_seconds: float = 15.0,
) -> tuple[bytes, str, str]:
    """Fetch a public URL through the pinned-address transport.

    Only the TCP address is pinned; Host, TLS SNI and redirect validation follow
    the same public-address rules as :class:`SourceFetcher`.
    """

    async def _run() -> tuple[bytes, str, str]:
        current = canonical_source_url(url)
        for _ in range(6):
            parsed = validate_source_url(current)
            host = parsed.hostname or ""
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
            addresses = await resolver(host, port)
            if not addresses:
                raise SourceFetchError("SOURCE_UNAVAILABLE", "This source hostname could not be resolved")
            if not all(public_address(address) for address in addresses):
                raise SourceFetchError("URL_BLOCKED", "This source resolves to a nonpublic address")
            async with httpx.AsyncClient(
                transport=transport_factory(host, addresses[0]),
                follow_redirects=False,
                trust_env=False,
                timeout=15,
                headers={
                    "Accept": accept,
                    "Accept-Encoding": "identity",
                    "User-Agent": "GraphMind-Import/1.0",
                },
            ) as client:
                async with client.stream("GET", current) as response:
                    if response.status_code in {301, 302, 303, 307, 308}:
                        location = response.headers.get("location")
                        if not location:
                            raise SourceFetchError(
                                "SOURCE_UNAVAILABLE", "This source has invalid redirects"
                            )
                        current = canonical_source_url(urljoin(current, location))
                        continue
                    if not 200 <= response.status_code < 300:
                        raise SourceFetchError(
                            "SOURCE_UNAVAILABLE", "This source does not permit public inspection"
                        )
                    raw = response.content if response.is_stream_consumed else b"".join(
                        [chunk async for chunk in response.aiter_raw()]
                    )
                    if len(raw) > MAX_SOURCE_BYTES:
                        raise SourceFetchError(
                            "SOURCE_SIZE_LIMIT", "This source exceeds the 2MB inspection limit"
                        )
                    mime = response.headers.get("content-type", "").split(";")[0].lower().strip()
                    return raw, mime, str(response.url)
        raise SourceFetchError("SOURCE_UNAVAILABLE", "This source has too many redirects")

    try:
        async with asyncio.timeout(min(15.0, max(0.001, timeout_seconds))):
            return await _run()
    except (TimeoutError, httpx.TimeoutException, httpcore.TimeoutException):
        raise SourceFetchError("SOURCE_TIMEOUT", "This source took too long to respond") from None
    except (httpx.HTTPError, httpcore.NetworkError, httpcore.ProtocolError, OSError):
        raise SourceFetchError("SOURCE_UNAVAILABLE", "This source could not be reached") from None


class DefaultMediaFetcher:
    """Production fetcher backed by the pinned public-address transport."""

    def __init__(
        self,
        *,
        source_fetcher: Optional[SourceFetcher] = None,
        resolver: Resolver = resolve_public_host,
        transport_factory: Callable[[str, str], httpx.AsyncBaseTransport] = PinnedTransport,
    ) -> None:
        self.source_fetcher = source_fetcher or SourceFetcher(
            resolver=resolver, transport_factory=transport_factory
        )
        self.resolver = resolver
        self.transport_factory = transport_factory

    async def fetch_url(self, url: str) -> FetchedSource:
        try:
            original = canonical_source_url(url.strip())
        except SourceFetchError:
            raise
        kind = classify_url_kind(original)
        if kind == "youtube":
            return await self._fetch_youtube(original)
        if kind == "github_readme":
            return await self._fetch_github(original)
        return await self._fetch_article(original)

    async def _fetch_article(self, url: str) -> FetchedSource:
        data = await self.source_fetcher.fetch(url)
        method = "html_text"
        if data.provenance.get("mime") == "text/plain":
            method = "plain_text"
        return FetchedSource(
            kind="article",
            title=data.title or urlsplit(data.url).hostname or "Imported article",
            text=data.evidence,
            canonical_url=data.url or url,
            extraction_method=method,
        )

    def _github_raw_candidates(self, url: str) -> List[str]:
        parsed = urlsplit(url)
        parts = [segment for segment in parsed.path.split("/") if segment]
        if len(parts) < 2:
            return []
        owner, repo = parts[0], parts[1]
        remainder = parts[2:]
        if len(remainder) >= 2 and remainder[0] in {"blob", "raw"}:
            branch = remainder[1]
            path = "/".join(remainder[2:])
            if path:
                return [f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path}"]
        if len(remainder) == 0:
            return [
                f"https://raw.githubusercontent.com/{owner}/{repo}/HEAD/README.md",
                f"https://raw.githubusercontent.com/{owner}/{repo}/main/README.md",
                f"https://raw.githubusercontent.com/{owner}/{repo}/master/README.md",
            ]
        return [url]

    async def _fetch_github(self, url: str) -> FetchedSource:
        candidates = self._github_raw_candidates(url)
        if not candidates:
            candidates = [url]
        last_error: Optional[SourceFetchError] = None
        for candidate in candidates:
            try:
                data = await self.source_fetcher.fetch(candidate)
            except SourceFetchError as exc:
                if exc.code == "URL_BLOCKED":
                    raise
                last_error = exc
                continue
            fallback_title = urlsplit(url).path.strip("/") or "GitHub README"
            title = (
                data.title
                if data.title
                and data.title
                not in {"raw.githubusercontent.com", "github.com", "www.github.com"}
                else fallback_title
            )
            return FetchedSource(
                kind="github_readme",
                title=title,
                text=data.evidence,
                canonical_url=url,
                extraction_method="github_readme",
            )
        if last_error is not None:
            raise last_error
        raise SourceFetchError("SOURCE_UNAVAILABLE", "This GitHub README could not be reached")

    async def _fetch_youtube(self, url: str) -> FetchedSource:
        video_id = youtube_video_id(url)
        if not video_id:
            raise SourceFetchError(
                "UNSUPPORTED_SOURCE", "Use a YouTube watch, share, embed or Shorts URL"
            )
        watch_url = f"https://www.youtube.com/watch?v={video_id}"
        title = f"YouTube video {video_id}"
        author: Optional[str] = None
        try:
            oembed_url = (
                "https://www.youtube.com/oembed?url="
                + quote(watch_url, safe="")
                + "&format=json"
            )
            raw, _, _ = await _pinned_get(
                oembed_url,
                accept="application/json",
                resolver=self.resolver,
                transport_factory=self.transport_factory,
            )
            metadata = json.loads(raw.decode("utf-8", errors="replace"))
            if isinstance(metadata, dict):
                title = str(metadata.get("title") or title).strip()[:300]
                author = str(metadata.get("author_name") or "").strip() or None
        except (SourceFetchError, ValueError, json.JSONDecodeError):
            # Metadata is best-effort; the watch page still carries captions.
            pass

        raw_page, _, _ = await _pinned_get(
            watch_url,
            accept="text/html",
            resolver=self.resolver,
            transport_factory=self.transport_factory,
        )
        page = raw_page.decode("utf-8", errors="replace")
        match = re.search(r'"captionTracks":\s*(\[.*?\])\s*,\s*"', page, re.DOTALL)
        if not match:
            raise SourceFetchError(
                "TRANSCRIPT_UNAVAILABLE",
                "This YouTube video has no public captions available to import",
            )
        try:
            tracks = json.loads(match.group(1))
        except json.JSONDecodeError:
            raise SourceFetchError(
                "TRANSCRIPT_UNAVAILABLE",
                "This YouTube video captions could not be parsed",
            ) from None
        if not isinstance(tracks, list) or not tracks:
            raise SourceFetchError(
                "TRANSCRIPT_UNAVAILABLE",
                "This YouTube video has no public captions available to import",
            )
        preferred = next(
            (t for t in tracks if isinstance(t, dict) and str(t.get("languageCode", "")).startswith("en")),
            tracks[0],
        )
        base_url = preferred.get("baseUrl") if isinstance(preferred, dict) else None
        if not isinstance(base_url, str) or not base_url:
            raise SourceFetchError(
                "TRANSCRIPT_UNAVAILABLE",
                "This YouTube video captions are unavailable",
            )
        caption_url = self._caption_url(base_url)
        caption_raw, _, _ = await _pinned_get(
            caption_url,
            accept="application/json,text/xml,text/plain",
            resolver=self.resolver,
            transport_factory=self.transport_factory,
        )
        transcript = self._parse_captions(caption_raw)
        if not transcript.strip():
            raise SourceFetchError(
                "TRANSCRIPT_UNAVAILABLE",
                "This YouTube video captions contained no readable text",
            )
        heading = f"# {title}" + (f"\n\nSource: {watch_url}\n" if author else "\n\n")
        return FetchedSource(
            kind="youtube",
            title=title,
            text=f"{heading}\n{transcript}",
            canonical_url=watch_url,
            extraction_method="youtube_captions",
        )

    @staticmethod
    def _caption_url(base_url: str) -> str:
        """Force the caption request to JSON3 by replacing any existing fmt param."""
        parsed = urlsplit(base_url)
        query = [(key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True) if key != "fmt"]
        query.append(("fmt", "json3"))
        return urlunsplit(
            (parsed.scheme, parsed.netloc, parsed.path, urlencode(query), parsed.fragment)
        )

    @staticmethod
    def _parse_captions(raw: bytes) -> str:
        text = raw.decode("utf-8", errors="replace")
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict):
            events = payload.get("events", [])
            lines: List[str] = []
            for event in events:
                if not isinstance(event, dict):
                    continue
                segments = event.get("segs") or []
                chunk = "".join(
                    str(seg.get("utf8", "")) for seg in segments if isinstance(seg, dict)
                )
                chunk = chunk.replace("\n", " ").strip()
                if chunk:
                    lines.append(chunk)
            if lines:
                return " ".join(lines)

        def clean(fragment: str) -> str:
            stripped = re.sub(r"<[^>]+>", " ", fragment)
            return " ".join(html_lib.unescape(stripped).split())

        # SRV3 timedtext XML uses <p><s>word</s></p> blocks.
        srv3_blocks = re.findall(r"<p\b[^>]*>(.*?)</p>", text, re.DOTALL)
        if srv3_blocks:
            parts = [clean(block) for block in srv3_blocks]
            transcript = " ".join(part for part in parts if part)
            if transcript:
                return transcript

        # Classic timedtext XML uses <text>...</text> elements.
        matches = re.findall(r"<text\b[^>]*>(.*?)</text>", text, re.DOTALL)
        if matches:
            parts = [clean(value) for value in matches]
            transcript = " ".join(part for part in parts if part)
            if transcript:
                return transcript

        # WebVTT fallback: drop header/metadata/timestamp lines, keep cue text.
        if text.lstrip().upper().startswith("WEBVTT"):
            cue_lines: List[str] = []
            for line in text.splitlines():
                stripped = line.strip()
                if (
                    not stripped
                    or stripped.upper().startswith(("WEBVTT", "NOTE", "STYLE", "REGION"))
                    or stripped.startswith(("Kind:", "Language:"))
                    or "-->" in stripped
                    or re.fullmatch(r"\d+", stripped)
                ):
                    continue
                cleaned = clean(stripped)
                if cleaned:
                    cue_lines.append(cleaned)
            return " ".join(cue_lines)
        return ""


HEADING_LINE_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*#*\s*$")
STOP_WORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "your", "you", "are",
    "was", "were", "have", "has", "had", "not", "but", "can", "will", "would", "should",
    "about", "then", "than", "when", "where", "which", "what", "how", "why", "its", "it's",
    "also", "more", "most", "some", "such", "only", "other", "over", "under", "between",
    "page", "document", "section", "chapter", "introduction", "conclusion", "summary",
    "using", "used", "use", "example", "examples", "http", "https", "www", "com",
}


def _split_sentences(text: str) -> List[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", text) if part.strip()]


def _truncate(text: str, limit: int) -> str:
    clean = " ".join(text.split())
    if len(clean) <= limit:
        return clean
    return clean[: max(0, limit - 1)].rstrip() + "…"


def extract_local_concepts(
    title: str, chunks: List[DocumentChunk], source_text: str, limit: int = 8
) -> List[ExtractedConcept]:
    """Deterministic heading/key-term concept extraction used as the local fallback."""
    concepts: List[ExtractedConcept] = []
    seen: set[str] = set()

    def add(name: str, description: str, excerpt: str = "") -> None:
        cleaned = " ".join(name.replace("#", " ").split()).strip(" -:*")
        if len(cleaned) < 2 or len(cleaned) > 120:
            return
        key = cleaned.lower()
        if key in seen or key == title.strip().lower():
            return
        seen.add(key)
        concepts.append(
            ExtractedConcept(
                name=cleaned[:200],
                description=_truncate(description, 600),
                excerpt=_truncate(excerpt, 400),
            )
        )

    # 1. Markdown headings with their surrounding chunk text as description.
    for line in source_text.splitlines():
        heading = HEADING_LINE_RE.match(line.strip())
        if not heading:
            continue
        name = heading.group(2).strip()
        lowest = name.lower()
        related = next(
            (
                chunk
                for chunk in chunks
                if chunk.section_header
                and chunk.section_header.strip().lower() == lowest
            ),
            None,
        )
        description = (
            related.content
            if related is not None
            else f"Section imported from {title}."
        )
        add(name, description, description[:300])
        if len(concepts) >= limit:
            return concepts

    # 2. Key terms / phrases from headings and high-frequency tokens.
    term_counts: Counter[str] = Counter()
    term_context: Dict[str, str] = {}
    for sentence in _split_sentences(source_text):
        cleaned = re.sub(r"\[[^\]]*\]", " ", sentence)
        cleaned = re.sub(r"[*_`#>]+", " ", cleaned)
        for word in re.findall(r"[A-Za-z][A-Za-z0-9+.#-]{2,}", cleaned):
            if word.lower() in STOP_WORDS or len(word) > 40:
                continue
            if word[0].isupper() or re.search(r"[.#+-]", word) or word.isupper():
                term_counts[word] += 1
                term_context.setdefault(word, sentence)
        for phrase in re.findall(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2})\b", cleaned):
            if phrase.lower() not in STOP_WORDS:
                term_counts[phrase] += 2
                term_context.setdefault(phrase, sentence)

    for term, _count in sorted(term_counts.items(), key=lambda item: (-item[1], item[0])):
        add(term, term_context.get(term, f"Key term from {title}."), term_context.get(term, ""))
        if len(concepts) >= limit:
            break

    if not concepts:
        # 3. Short-text fallback: first distinctive sentence becomes the concept.
        first = next(iter(_split_sentences(source_text)), title)
        add(_truncate(title, 80), first, first)
    return concepts[:limit]


class ProviderConceptExtractor:
    """Concept extraction through the existing ai_core provider abstraction.

    The provider is only consulted when a non-mock provider is configured (or
    explicitly injected in tests). Any provider error falls back to the
    deterministic local extractor so imports never fail on model availability.
    """

    def __init__(self, provider: Any = None, *, local_fallback: bool = True) -> None:
        self.provider = provider
        self.local_fallback = local_fallback

    @classmethod
    def from_settings(cls) -> "ProviderConceptExtractor":
        settings_obj = get_settings()
        provider: Any = None
        try:
            if settings_obj.ENVIRONMENT != "test":
                candidate = get_provider(settings_obj.DEFAULT_PROVIDER)
                if candidate is not None and not isinstance(candidate, MockProvider):
                    provider = candidate
        except Exception:
            provider = None
        return cls(provider=provider)

    async def extract(
        self, title: str, chunks: List[DocumentChunk], source_text: str
    ) -> List[ExtractedConcept]:
        if self.provider is not None and not isinstance(self.provider, MockProvider):
            try:
                concepts = await self._extract_with_provider(title, chunks, source_text)
                if concepts:
                    return concepts
            except Exception as exc:  # noqa: BLE001 - degrade to local extraction
                logger.warning("Concept provider extraction failed; using local fallback", error=str(exc))
        if not self.local_fallback:
            return []
        return extract_local_concepts(title, chunks, source_text)

    async def _extract_with_provider(
        self, title: str, chunks: List[DocumentChunk], source_text: str
    ) -> List[ExtractedConcept]:
        from ai_core.base import ChatMessage, ModelConfig

        excerpt = "\n\n".join(chunk.content for chunk in chunks[:4])[:6000]
        prompt = (
            "Extract the key learning concepts from the source below. "
            'Return ONLY a JSON array of objects with keys "name" and "description". '
            "At most 8 concepts, each name under 120 characters.\n\n"
            f"Title: {title}\n\nSource:\n{excerpt}"
        )
        result = await self.provider.generate(
            [ChatMessage.user(prompt)],
            config=ModelConfig(model_name="concept-extraction", max_tokens=800, temperature=0.1),
        )
        content = str(getattr(result, "content", "") or "")
        start = content.find("[")
        end = content.rfind("]")
        if start == -1 or end <= start:
            return []
        parsed = json.loads(content[start : end + 1])
        if not isinstance(parsed, list):
            return []
        concepts: List[ExtractedConcept] = []
        seen: set[str] = set()
        for item in parsed[:8]:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()[:200]
            description = str(item.get("description") or "").strip()[:600]
            if len(name) < 2 or name.lower() in seen:
                continue
            seen.add(name.lower())
            concepts.append(ExtractedConcept(name=name, description=description, excerpt=description[:300]))
        return concepts


def _provenance_base(
    *,
    kind: str,
    title: str,
    source_url: Optional[str],
    filename: Optional[str],
    fetched_at: datetime,
    chunk_count: int,
    extraction_method: str,
) -> Dict[str, Any]:
    return {
        "kind": kind,
        "title": _truncate(title, 300),
        "source_url": source_url,
        "filename": filename,
        "fetched_at": fetched_at.isoformat(),
        "chunk_count": chunk_count,
        "extraction_method": extraction_method,
        "source_type": kind,
    }


class ImportService:
    """Builds and persists a provenance-tagged workspace graph draft."""

    def __init__(
        self,
        *,
        fetcher: Optional[MediaFetcher] = None,
        extractor: Optional[ConceptExtractor] = None,
        chunker: Optional[ChunkingService] = None,
    ) -> None:
        self.fetcher = fetcher or DefaultMediaFetcher()
        self.extractor = extractor or ProviderConceptExtractor.from_settings()
        self.chunker = chunker or ChunkingService()

    @staticmethod
    def _map_fetch_error(exc: SourceFetchError) -> ImportServiceError:
        code = exc.code
        message = str(exc)
        if code == "URL_BLOCKED":
            return ImportServiceError(code, message, status_code=400, retryable=False)
        if code in {"UNSUPPORTED_SOURCE", "SOURCE_SIZE_LIMIT"}:
            return ImportServiceError(code, message, status_code=422, retryable=False)
        if code in {"TRANSCRIPT_UNAVAILABLE", "SOURCE_UNAVAILABLE", "SOURCE_TIMEOUT"}:
            return ImportServiceError(code, message, status_code=502, retryable=True)
        return ImportServiceError(code, message, status_code=400, retryable=False)

    async def import_url(
        self, db: AsyncSession, workspace: Workspace, url: str
    ) -> Dict[str, Any]:
        raw_url = (url or "").strip()
        if not raw_url:
            raise ImportServiceError(
                "VALIDATION_ERROR", "A source URL is required.", status_code=400
            )
        if len(raw_url) > 2048 or any(ord(ch) < 33 for ch in raw_url):
            raise ImportServiceError(
                "VALIDATION_ERROR", "The source URL is invalid.", status_code=400
            )
        try:
            validate_source_url(raw_url)
        except SourceFetchError as exc:
            raise self._map_fetch_error(exc) from None
        try:
            fetched = await self.fetcher.fetch_url(raw_url)
        except SourceFetchError as exc:
            raise self._map_fetch_error(exc) from None
        except ImportServiceError:
            raise
        except Exception as exc:  # noqa: BLE001 - never leak internals
            logger.warning("Import fetch failed", error=str(exc))
            raise ImportServiceError(
                "SOURCE_UNAVAILABLE",
                "This source could not be imported right now.",
                status_code=502,
                retryable=True,
            ) from None
        if not fetched.text.strip():
            raise ImportServiceError(
                "UNSUPPORTED_SOURCE",
                "This source contains no readable text to import.",
                status_code=422,
            )
        return await self._persist_draft(
            db,
            workspace,
            fetched=fetched,
            filename=fetched.filename,
            parser_label=fetched.filename or fetched.kind,
            file_category="markdown" if (fetched.filename or "").endswith(".md") else "document",
        )

    async def import_file(
        self,
        db: AsyncSession,
        workspace: Workspace,
        *,
        filename: str,
        content: bytes,
        content_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        safe_filename = os.path.basename(filename or "").strip() or "uploaded_document"
        ext = os.path.splitext(safe_filename.lower())[1]
        normalized_mime = (content_type or "").lower().split(";")[0].strip()
        allowed_mime = {
            "application/pdf",
            "text/plain",
            "text/markdown",
            "text/x-markdown",
            "application/octet-stream",
        }
        if ext not in SUPPORTED_DOCUMENT_EXTENSIONS:
            raise ImportServiceError(
                "UNSUPPORTED_SOURCE",
                "Only PDF, TXT and Markdown documents can be imported.",
                status_code=422,
            )
        if normalized_mime and normalized_mime not in allowed_mime and not normalized_mime.startswith("text/"):
            raise ImportServiceError(
                "UNSUPPORTED_SOURCE",
                "Only PDF, TXT and Markdown documents can be imported.",
                status_code=422,
            )
        if not content:
            raise ImportServiceError(
                "VALIDATION_ERROR", "The selected file is empty.", status_code=400
            )
        if len(content) > MAX_FILE_SIZE_BYTES:
            raise ImportServiceError(
                "VALIDATION_ERROR", "The selected file exceeds the 20MB import limit.", status_code=400
            )
        mime = "application/pdf" if ext == ".pdf" or normalized_mime == "application/pdf" else "text/plain"
        extracted = await anyio.to_thread.run_sync(
            extract_reference_text, content, mime, abandon_on_cancel=True
        )
        if extracted.error:
            raise ImportServiceError(
                "UNSUPPORTED_SOURCE", extracted.error, status_code=422
            )
        text = "\n\n".join(
            f"--- Page {locator.split()[-1]} ---\n{value}" if locator.startswith("Page ") else f"# {safe_filename}\n\n{value}"
            for locator, value in extracted.sections
        )
        if not text.strip():
            raise ImportServiceError(
                "UNSUPPORTED_SOURCE",
                "No readable text was found in this document.",
                status_code=422,
            )
        warnings: List[str] = []
        if extracted.limited:
            warnings.append("The document was truncated to the 2MB extraction limit.")
        fetched = FetchedSource(
            kind="document",
            title=os.path.splitext(safe_filename)[0] or safe_filename,
            text=text,
            canonical_url=None,
            extraction_method="document_pdf" if mime == "application/pdf" else "document_text",
            filename=safe_filename,
            warnings=tuple(warnings),
        )
        file_category = "markdown" if ext in {".md", ".markdown"} else (
            "pdf" if mime == "application/pdf" else "document"
        )
        return await self._persist_draft(
            db,
            workspace,
            fetched=fetched,
            filename=safe_filename,
            parser_label=safe_filename,
            file_category=file_category,
        )

    async def _persist_draft(
        self,
        db: AsyncSession,
        workspace: Workspace,
        *,
        fetched: FetchedSource,
        filename: Optional[str],
        parser_label: str,
        file_category: str,
    ) -> Dict[str, Any]:
        chunks = self.chunker.chunk_document(
            filename=parser_label,
            content=fetched.text,
            file_category=file_category,
            metadata={"import_kind": fetched.kind},
        )
        if not chunks:
            # Very short text may produce no chunk in specialized chunkers.
            chunks = self.chunker.chunk_document(
                filename="import.txt",
                content=fetched.text,
                file_category="document",
                metadata={"import_kind": fetched.kind},
            )
        if not chunks:
            raise ImportServiceError(
                "UNSUPPORTED_SOURCE",
                "No readable text could be chunked from this source.",
                status_code=422,
            )
        concepts = await self.extractor.extract(fetched.title, chunks, fetched.text)
        if not concepts:
            concepts = [ExtractedConcept(name=_truncate(fetched.title, 120), description=_truncate(fetched.text, 400))]
        concepts = concepts[:8]

        fetched_at = datetime.now(timezone.utc)
        provenance = _provenance_base(
            kind=fetched.kind,
            title=fetched.title,
            source_url=fetched.canonical_url,
            filename=filename,
            fetched_at=fetched_at,
            chunk_count=len(chunks),
            extraction_method=fetched.extraction_method,
        )

        summary = _truncate(fetched.text, 900)
        root = NodeModel(
            workspace_id=workspace.id,
            parent_id=None,
            role="assistant",
            content=(
                f"# {fetched.title}\n\n"
                f"Imported {fetched.kind.replace('_', ' ')} | {len(chunks)} chunk(s) | "
                f"{len(concepts)} concept(s)\n\n{summary}"
            ),
            provider="import",
            model=fetched.extraction_method,
            position_x=0.0,
            position_y=0.0,
            metadata_payload={
                "import_provenance": provenance,
                "import_chunks": [
                    {
                        "index": chunk.chunk_index,
                        "section": chunk.section_header,
                        "page": chunk.page_number,
                        "excerpt": _truncate(chunk.content, 240),
                    }
                    for chunk in chunks[:12]
                ],
            },
        )
        db.add(root)
        await db.flush()

        created_nodes = 1
        created_edges = 0
        created_concepts = 0
        for index, concept in enumerate(concepts):
            angle = (2 * math.pi * index) / max(len(concepts), 1)
            radius = 260.0 + (index % 2) * 90.0
            node_provenance = {**provenance, "concept_name": concept.name}
            node = NodeModel(
                workspace_id=workspace.id,
                parent_id=root.id,
                role="assistant",
                content=(
                    f"## {concept.name}\n\n{concept.description}"
                    + (f"\n\n> {concept.excerpt}" if concept.excerpt and concept.excerpt not in concept.description else "")
                ),
                provider="import",
                model=fetched.extraction_method,
                position_x=float(int(radius * math.cos(angle))),
                position_y=float(int(radius * math.sin(angle))),
                metadata_payload={"import_provenance": node_provenance},
            )
            db.add(node)
            await db.flush()
            edge = EdgeModel(
                workspace_id=workspace.id,
                source_id=root.id,
                target_id=node.id,
                relation_type="import",
                highlighted_context=None,
            )
            db.add(edge)

            concept_row = ConceptModel(
                workspace_id=workspace.id,
                name=concept.name[:255],
                description=concept.description or None,
                mastery_level="unexplored",
                confidence_score=0.0,
                metadata_payload={"import_provenance": node_provenance},
            )
            db.add(concept_row)
            await db.flush()
            await db.execute(
                node_concepts.insert().values(
                    node_id=node.id,
                    concept_id=concept_row.id,
                    created_at=fetched_at,
                )
            )
            created_nodes += 1
            created_edges += 1
            created_concepts += 1
        await db.flush()

        logger.info(
            "Imported source into workspace graph draft",
            workspace_id=workspace.id,
            kind=fetched.kind,
            nodes=created_nodes,
            concepts=created_concepts,
            chunks=len(chunks),
        )
        return {
            "workspace_id": workspace.id,
            "root_node_id": root.id,
            "kind": fetched.kind,
            "title": fetched.title,
            "provenance": provenance,
            "created_nodes": created_nodes,
            "created_edges": created_edges,
            "created_concepts": created_concepts,
            "chunk_count": len(chunks),
            "warnings": list(fetched.warnings),
            "extraction_method": fetched.extraction_method,
        }
