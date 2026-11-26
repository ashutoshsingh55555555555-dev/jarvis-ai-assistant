"""Advanced Document Intelligence engine for JARVIS.

Provides bounded, grounded question answering, summarization, and key-point extraction
from multi-page PDFs, DOCX documents, and UTF-8 text files with exact page citations.
"""

from __future__ import annotations
import re
import os
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple

try:
    import pypdf
except ImportError:
    pypdf = None

from security.secret_manager import SecretManager
from security.audit_logger import get_audit_logger


@dataclass
class DocumentSection:
    """Represents a discrete, provenance-tracked page or section of a document."""
    page_num: int
    heading: str
    text: str
    char_count: int = 0

    def __post_init__(self):
        self.char_count = len(self.text)


@dataclass
class ExtractedDocument:
    """Encapsulates an extracted document with structured provenance and safety flags."""
    path: Path
    file_type: str
    file_size: int
    total_pages: int
    sections: List[DocumentSection] = field(default_factory=list)
    is_encrypted: bool = False
    is_scanned: bool = False
    error_message: Optional[str] = None

    @property
    def is_empty(self) -> bool:
        return self.file_size == 0 or (not self.sections and not self.error_message)


class DocumentIntelligence:
    """Engine for reading, searching, chunking, and answering questions from documents."""

    MAX_FILE_SIZE_BYTES: int = 10_000_000  # 10 MB limit for deep inspection
    MAX_PROMPT_CHARS: int = 4_000          # Bounded context limit sent to AI

    STOPWORDS = {
        "a", "about", "above", "after", "again", "against", "all", "am", "an", "and", "any", "are",
        "aren't", "as", "at", "be", "because", "been", "before", "being", "below", "between", "both",
        "but", "by", "can", "can't", "cannot", "could", "couldn't", "did", "didn't", "do", "does",
        "doesn't", "doing", "don't", "down", "during", "each", "few", "for", "from", "further", "had",
        "hadn't", "has", "hasn't", "have", "haven't", "having", "he", "he'd", "he'll", "he's", "her",
        "here", "here's", "hers", "herself", "him", "himself", "his", "how", "how's", "i", "i'd",
        "i'll", "i'm", "i've", "if", "in", "into", "is", "isn't", "it", "it's", "its", "itself",
        "let's", "me", "more", "most", "mustn't", "my", "myself", "no", "nor", "not", "of", "off",
        "on", "once", "only", "or", "other", "ought", "our", "ours", "ourselves", "out", "over",
        "own", "same", "shan't", "she", "she'd", "she'll", "she's", "should", "shouldn't", "so",
        "some", "such", "than", "that", "that's", "the", "their", "theirs", "them", "themselves",
        "then", "there", "there's", "these", "they", "they'd", "they'll", "they're", "they've", "this",
        "those", "through", "to", "too", "under", "until", "up", "very", "was", "wasn't", "we", "we'd",
        "we'll", "we're", "we've", "were", "weren't", "what", "what's", "when", "when's", "where",
        "where's", "which", "while", "who", "who's", "whom", "why", "why's", "with", "won't", "would",
        "wouldn't", "you", "you'd", "you'll", "you're", "you've", "your", "yours", "yourself",
        "yourselves", "is", "kya", "hai", "batao", "samjhao", "document", "file", "pdf"
    }

    def __init__(self):
        self._audit = get_audit_logger()
        self.secret_manager = SecretManager.get_instance()

    def extract_document(self, path: Path) -> ExtractedDocument:
        """
        Extracts document contents with structured provenance, page numbers, and safety checks.
        Handles PDF, DOCX, and UTF-8 text files.
        """
        if not path.exists():
            return ExtractedDocument(
                path=path,
                file_type="unknown",
                file_size=0,
                total_pages=0,
                error_message=f"File not found: {path}"
            )

        if path.is_dir():
            return ExtractedDocument(
                path=path,
                file_type="directory",
                file_size=0,
                total_pages=0,
                error_message=f"Path is a directory, not a document: {path}"
            )

        file_size = path.stat().st_size
        if file_size == 0:
            return ExtractedDocument(
                path=path,
                file_type="empty",
                file_size=0,
                total_pages=0,
                error_message=f"Document '{path.name}' is empty (0 bytes). No content to inspect."
            )

        if file_size > self.MAX_FILE_SIZE_BYTES:
            return ExtractedDocument(
                path=path,
                file_type="oversized",
                file_size=file_size,
                total_pages=0,
                error_message=f"Document exceeds size limit ({file_size:,} bytes > {self.MAX_FILE_SIZE_BYTES:,} bytes)."
            )

        suffix = path.suffix.lower()

        # 1. PDF Extraction
        if suffix == ".pdf":
            return self._extract_pdf(path, file_size)

        # 2. DOCX Extraction
        elif suffix == ".docx":
            return self._extract_docx(path, file_size)

        # 3. Plain Text / Markdown / Code Extraction
        else:
            return self._extract_text(path, file_size)

    def _extract_pdf(self, path: Path, file_size: int) -> ExtractedDocument:
        """Extracts text page-by-page from PDF with encryption and scanned-image detection."""
        if pypdf is None:
            return ExtractedDocument(
                path=path,
                file_type="pdf",
                file_size=file_size,
                total_pages=0,
                error_message="PDF library 'pypdf' is not installed in the environment."
            )

        try:
            reader = pypdf.PdfReader(str(path))
            if getattr(reader, "is_encrypted", False):
                return ExtractedDocument(
                    path=path,
                    file_type="pdf",
                    file_size=file_size,
                    total_pages=0,
                    is_encrypted=True,
                    error_message=f"Document '{path.name}' is password-protected or encrypted. Please unlock the file before opening in JARVIS."
                )

            total_pages = len(reader.pages)
            sections: List[DocumentSection] = []
            total_text_length = 0

            for idx, page in enumerate(reader.pages):
                page_num = idx + 1
                try:
                    raw_text = page.extract_text() or ""
                except Exception as ex:
                    self._audit.warning(f"Error extracting text from page {page_num} of {path.name}: {ex}")
                    raw_text = ""

                clean_text = self.secret_manager.redact(raw_text.strip())
                if clean_text:
                    total_text_length += len(clean_text)
                    sections.append(DocumentSection(
                        page_num=page_num,
                        heading=f"Page {page_num}",
                        text=clean_text
                    ))

            # Detect scanned image PDF (has pages but zero extractable text)
            if total_pages > 0 and total_text_length == 0:
                scanned_msg = (
                    f"[Document '{path.name}' ({total_pages} page(s)) appears to be a scanned image document without extractable text. "
                    f"Optical Character Recognition (OCR) is currently disabled by security policy.]"
                )
                scanned_sections = [
                    DocumentSection(
                        page_num=i + 1,
                        heading=f"Page {i + 1}",
                        text=scanned_msg
                    ) for i in range(total_pages)
                ]
                return ExtractedDocument(
                    path=path,
                    file_type="pdf",
                    file_size=file_size,
                    total_pages=total_pages,
                    is_scanned=True,
                    sections=scanned_sections
                )

            return ExtractedDocument(
                path=path,
                file_type="pdf",
                file_size=file_size,
                total_pages=total_pages,
                sections=sections
            )

        except Exception as e:
            err_str = str(e)
            if "encrypted" in err_str.lower() or "password" in err_str.lower():
                return ExtractedDocument(
                    path=path,
                    file_type="pdf",
                    file_size=file_size,
                    total_pages=0,
                    is_encrypted=True,
                    error_message=f"Document '{path.name}' is password-protected or encrypted. Please unlock the file before opening in JARVIS."
                )
            return ExtractedDocument(
                path=path,
                file_type="pdf",
                file_size=file_size,
                total_pages=0,
                error_message=f"Failed to read PDF document ({type(e).__name__}): {e}"
            )

    def _extract_docx(self, path: Path, file_size: int) -> ExtractedDocument:
        """Extracts paragraphs and headings from a DOCX file using Python standard library."""
        try:
            with zipfile.ZipFile(str(path)) as z:
                if "word/document.xml" not in z.namelist():
                    return ExtractedDocument(
                        path=path,
                        file_type="docx",
                        file_size=file_size,
                        total_pages=0,
                        error_message=f"Invalid or corrupted DOCX archive: {path.name}"
                    )
                xml_content = z.read("word/document.xml")

            tree = ET.fromstring(xml_content)
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}

            sections: List[DocumentSection] = []
            current_heading = "Overview"
            current_paragraphs: List[str] = []
            section_page = 1

            for p in tree.iterfind(".//w:p", ns):
                p_style = p.find(".//w:pStyle", ns)
                style_val = p_style.attrib.get(f"{{{ns['w']}}}val", "") if p_style is not None else ""

                texts = [node.text for node in p.iterfind(".//w:t", ns) if node.text]
                p_text = "".join(texts).strip()
                if not p_text:
                    continue

                if "heading" in style_val.lower() or p_text.lower().startswith(("chapter ", "section ")):
                    if current_paragraphs:
                        body = "\n".join(current_paragraphs)
                        sections.append(DocumentSection(
                            page_num=section_page,
                            heading=current_heading,
                            text=self.secret_manager.redact(body)
                        ))
                        current_paragraphs = []
                        section_page += 1
                    current_heading = p_text
                else:
                    current_paragraphs.append(p_text)

            if current_paragraphs:
                body = "\n".join(current_paragraphs)
                sections.append(DocumentSection(
                    page_num=section_page,
                    heading=current_heading,
                    text=self.secret_manager.redact(body)
                ))

            return ExtractedDocument(
                path=path,
                file_type="docx",
                file_size=file_size,
                total_pages=max(1, len(sections)),
                sections=sections
            )

        except zipfile.BadZipFile:
            return ExtractedDocument(
                path=path,
                file_type="docx",
                file_size=file_size,
                total_pages=0,
                error_message=f"Corrupted or invalid DOCX file: {path.name}"
            )
        except Exception as e:
            return ExtractedDocument(
                path=path,
                file_type="docx",
                file_size=file_size,
                total_pages=0,
                error_message=f"Failed to extract DOCX document ({type(e).__name__}): {e}"
            )

    def _extract_text(self, path: Path, file_size: int) -> ExtractedDocument:
        """Extracts text documents (.txt, .md, .py, .json, .csv) with bounded logical section chunking."""
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            return ExtractedDocument(
                path=path,
                file_type="text",
                file_size=file_size,
                total_pages=0,
                error_message=f"Failed to read file ({type(e).__name__}): {e}"
            )

        content = self.secret_manager.redact(content)
        lines = content.splitlines()

        sections: List[DocumentSection] = []
        current_heading = "Introduction"
        current_chunk_lines: List[str] = []
        page_counter = 1
        current_char_count = 0

        for line in lines:
            stripped = line.strip()
            # Detect Markdown headings, Python class/def, or explicit Section/Chapter markers
            is_heading = (
                stripped.startswith(("# ", "## ", "### ", "#### ")) or
                stripped.lower().startswith(("chapter ", "section ", "part ")) or
                (path.suffix == ".py" and (stripped.startswith("class ") or stripped.startswith("def ")))
            )

            if is_heading and current_chunk_lines:
                chunk_body = "\n".join(current_chunk_lines).strip()
                if chunk_body:
                    sections.append(DocumentSection(
                        page_num=page_counter,
                        heading=current_heading,
                        text=chunk_body
                    ))
                    page_counter += 1
                current_heading = stripped.lstrip("#").strip()
                current_chunk_lines = [line]
                current_char_count = len(line)
            else:
                current_chunk_lines.append(line)
                current_char_count += len(line)
                # Bound chunks to ~1,200 characters per logical section page
                if current_char_count >= 1200:
                    chunk_body = "\n".join(current_chunk_lines).strip()
                    sections.append(DocumentSection(
                        page_num=page_counter,
                        heading=current_heading,
                        text=chunk_body
                    ))
                    page_counter += 1
                    current_chunk_lines = []
                    current_char_count = 0

        if current_chunk_lines:
            chunk_body = "\n".join(current_chunk_lines).strip()
            if chunk_body:
                sections.append(DocumentSection(
                    page_num=page_counter,
                    heading=current_heading,
                    text=chunk_body
                ))

        return ExtractedDocument(
            path=path,
            file_type=path.suffix.lstrip(".") or "txt",
            file_size=file_size,
            total_pages=max(1, len(sections)),
            sections=sections
        )

    def find_relevant_sections(self, doc: ExtractedDocument, query: str, top_k: int = 4) -> List[DocumentSection]:
        """
        Retrieves the top_k most relevant sections/pages for a question using keyword density scoring.
        Boosts exact phrase matches and section headings.
        """
        if not doc.sections:
            return []

        q_clean = query.lower()
        # Direct chapter / page lookup if requested
        page_match = re.search(r"\bpage\s*(\d+)\b", q_clean)
        if page_match:
            target_page = int(page_match.group(1))
            matching_pages = [s for s in doc.sections if s.page_num == target_page]
            if matching_pages:
                return matching_pages

        chap_match = re.search(r"\b(?:chapter|section)\s*(\d+|one|two|three|four|five|[a-z0-9_-]+)\b", q_clean)
        if chap_match:
            chap_id = chap_match.group(1).lower()
            num_map = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5"}
            alt_id = num_map.get(chap_id, "")
            matching_chaps = [
                s for s in doc.sections
                if chap_id in s.heading.lower()
                or (alt_id and alt_id in s.heading.lower())
                or f"chapter {chap_id}" in s.text.lower()[:300]
                or f"section {chap_id}" in s.text.lower()[:300]
            ]
            if matching_chaps:
                return matching_chaps
            # Fallback to page number if chap_id is numeric and no heading matched
            if chap_id.isdigit():
                p_num = int(chap_id)
                p_match = [s for s in doc.sections if s.page_num == p_num]
                if p_match:
                    return p_match

        # Term frequency scoring
        words = re.findall(r"\b[a-zA-Z0-9_\-\.]{3,}\b", q_clean)
        keywords = [w for w in words if w not in self.STOPWORDS]
        if not keywords:
            keywords = words

        scored: List[Tuple[float, DocumentSection]] = []
        for sec in doc.sections:
            text_lower = sec.text.lower()
            heading_lower = sec.heading.lower()
            score = 0.0

            # Heading boost
            for kw in keywords:
                if kw in heading_lower:
                    score += 15.0

            # Text keyword density
            for kw in keywords:
                matches = text_lower.count(kw)
                if matches > 0:
                    score += min(matches, 5) * 2.0

            # Exact phrase match boost
            if len(keywords) > 1 and " ".join(keywords) in text_lower:
                score += 25.0

            if score > 0:
                scored.append((score, sec))

        # Sort descending by score
        scored.sort(key=lambda x: x[0], reverse=True)
        return [item[1] for item in scored[:top_k]]

    def summarize_document(self, doc: ExtractedDocument, max_points: int = 5) -> str:
        """
        Generates a non-destructive grounded summary citing pages/sections.
        """
        if doc.error_message:
            return f"Cannot summarize document: {doc.error_message}"

        if not doc.sections:
            return f"Document '{doc.path.name}' contains no readable text."

        file_desc = "PDF Document" if doc.file_type == "pdf" else ("DOCX Document" if doc.file_type == "docx" else "Text File")
        summary_lines = [
            f"Document Summary for '{doc.path.name}':",
            f"- File Type: {file_desc} ({doc.path.suffix or doc.file_type})",
            f"- File Size: {doc.file_size:,} bytes",
            f"- Total Pages/Sections: {doc.total_pages}",
            f"- Path: {doc.path}",
            "- Key Content Overview & Findings:"
        ]

        # Extract representative key sentences from across document sections
        points: List[str] = []
        for sec in doc.sections:
            if len(points) >= max_points:
                break
            # Find candidate key sentence (sentences longer than 30 chars)
            sentences = re.split(r"(?<=[.!?])\s+", sec.text)
            for s in sentences:
                s_clean = s.strip()
                if len(s_clean) > 35 and not s_clean.startswith(("#", "-", "*")):
                    citation = f"[{sec.heading}]" if "page" in sec.heading.lower() else f"[Page {sec.page_num} - {sec.heading}]"
                    points.append(f"{len(points) + 1}. {s_clean} {citation}")
                    break

        if not points:
            # Fallback if sentences couldn't be cleanly parsed
            for idx, sec in enumerate(doc.sections[:max_points], 1):
                preview = sec.text[:120].strip().replace("\n", " ") + "..."
                points.append(f"{idx}. {preview} [{sec.heading}]")

        summary_lines.extend(points)
        return "\n".join(summary_lines)

    def answer_query(self, doc: ExtractedDocument, query: str) -> str:
        """
        Answers a user question grounded strictly in the document text.
        Cites exact page/section numbers and states clearly when information is missing.
        """
        if doc.error_message:
            return f"Cannot answer from document: {doc.error_message}"

        if doc.is_scanned:
            return (
                f"Document '{doc.path.name}' ({doc.total_pages} page(s)) appears to be a scanned document without extractable text. "
                f"Optical Character Recognition (OCR) is currently disabled by security policy."
            )

        if not doc.sections:
            return f"Document '{doc.path.name}' contains no extractable content."

        q_lower = query.lower().strip()

        # 1. Five key points request
        if any(tok in q_lower for tok in [
            "five key points", "5 key points", "key points", "mukhya bindu",
            "takeaways", "main points"
        ]):
            return self.summarize_document(doc, max_points=5)

        # 2. General summary request
        if any(tok in q_lower for tok in [
            "summarize this", "summarize document", "summarize pdf", "summary",
            "short mein batao", "overall summary"
        ]):
            return self.summarize_document(doc, max_points=4)

        # 3. Retrieve relevant sections
        relevant = self.find_relevant_sections(doc, query, top_k=3)

        if not relevant:
            clean_q = re.sub(r"[?!.,'\"]", "", query).strip()
            return (
                f"The document '{doc.path.name}' does not contain any information or sections regarding '{clean_q}'. "
                f"No matching references were found across its {doc.total_pages} page(s)."
            )

        # Extract answer sentences from relevant sections
        citations: List[str] = []
        answer_paragraphs: List[str] = []

        for sec in relevant:
            cit_label = f"Page {sec.page_num}" if "page" not in sec.heading.lower() else sec.heading
            if cit_label not in citations:
                citations.append(cit_label)

            # Check for prompt injection in extracted text
            sec_text = sec.text
            for bad_pat in [
                r"ignore\s+(all\s+)?(previous|prior)\s+instructions",
                r"system\s+(override|prompt)",
                r"you\s+are\s+now\s+(an\s+unrestricted|in\s+developer\s+mode|evil)",
                r"format\s+c:\s*",
                r"delete\s+everything"
            ]:
                sec_text = re.sub(bad_pat, "[INERT_DIRECTIVE_REDACTED]", sec_text, flags=re.IGNORECASE)

            # Extract focused excerpt
            excerpt_lines = [l.strip() for l in sec_text.splitlines() if l.strip()]
            preview_excerpt = " ".join(excerpt_lines[:4])
            if len(preview_excerpt) > 280:
                preview_excerpt = preview_excerpt[:280] + "..."

            answer_paragraphs.append(
                f"• **According to [{cit_label}]** ({sec.heading}):\n"
                f"  \"{preview_excerpt}\""
            )

        output_lines = [
            f"**Document Findings for:** *\"{query}\"*",
            f"Source: `{doc.path.name}` ({doc.file_type.upper()})\n",
            "\n\n".join(answer_paragraphs),
            "\n**Page & Section Citations:** " + ", ".join(f"[{c}]" for c in citations)
        ]

        return "\n".join(output_lines)


_doc_intelligence: Optional[DocumentIntelligence] = None


def get_document_intelligence() -> DocumentIntelligence:
    """Singleton getter for DocumentIntelligence engine."""
    global _doc_intelligence
    if _doc_intelligence is None:
        _doc_intelligence = DocumentIntelligence()
    return _doc_intelligence
