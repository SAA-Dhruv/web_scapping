from __future__ import annotations

import json
from dataclasses import dataclass

import httpx

from app.core.config import settings
from app.utils.url_utils import is_schema_or_metadata_url, should_never_save_as_document


@dataclass
class VerificationResult:
    accepted: bool
    reason: str
    confidence: float = 0.0


class DocumentVerifier:
    def __init__(self) -> None:
        self.tender_keywords = {
            'tender', 'procurement', 'contract', 'buyer', 'supplier', 'award', 'notice',
            'ocid', 'cpv', 'deadline', 'bid', 'submission', 'procedure', 'authority',
            'find a tender', 'contracting authority', 'opportunity', 'framework',
            'invitation to tender', 'itt', 'request for proposal', 'rfp', 'specification',
            'evaluation', 'pricing', 'commercial', 'technical response', 'statement of requirements',
            'service specification', 'terms and conditions', 'contract notice', 'award criteria',
        }
        self.allowed_real_document_types = {'pdf', 'doc', 'docx', 'xls', 'xlsx', 'csv', 'ppt', 'pptx', 'zip', 'rtf', 'odt', 'ods'}

    async def verify(
        self,
        *,
        url: str,
        filename: str,
        file_type: str,
        source_page_url: str,
        notice_id: str | None,
        extracted_text: str = '',
        generated_from_notice: bool = False,
    ) -> VerificationResult:
        deterministic = self._deterministic_verify(
            url=url,
            filename=filename,
            file_type=file_type,
            source_page_url=source_page_url,
            notice_id=notice_id,
            extracted_text=extracted_text,
            generated_from_notice=generated_from_notice,
        )

        if not deterministic.accepted:
            return deterministic

        if settings.verify_with_mistral and settings.mistral_api_key and extracted_text.strip():
            return await self._mistral_verify(
                url=url,
                filename=filename,
                file_type=file_type,
                text=extracted_text[:5000],
                deterministic_reason=deterministic.reason,
            )

        return deterministic

    def _deterministic_verify(
        self,
        *,
        url: str,
        filename: str,
        file_type: str,
        source_page_url: str,
        notice_id: str | None,
        extracted_text: str,
        generated_from_notice: bool,
    ) -> VerificationResult:
        file_type = (file_type or '').lower().lstrip('.')
        lower_url = (url or '').lower()
        lower_file = (filename or '').lower()
        lower_source = (source_page_url or '').lower()
        text = (extracted_text or '').lower()

        if file_type not in self.allowed_real_document_types:
            return VerificationResult(False, f'blocked_non_document_type:{file_type}', 0.99)

        if should_never_save_as_document(lower_url, file_type) or is_schema_or_metadata_url(lower_url) or is_schema_or_metadata_url(lower_file):
            return VerificationResult(False, 'schema_or_metadata_document_rejected', 0.99)

        if generated_from_notice:
            return VerificationResult(True, 'generated_pdf_from_tender_notice_page', 0.85)

        if '/notice/attachment/' in lower_url:
            return VerificationResult(True, 'find_tender_notice_attachment_url', 0.96)

        if notice_id and f'/notice/{notice_id.lower()}' in lower_url and lower_url.rstrip('/').endswith('/pdf'):
            return VerificationResult(True, 'find_tender_notice_pdf_endpoint', 0.90)

        if notice_id and (f'/notice/{notice_id.lower()}' in lower_source or f'/notice/{notice_id.lower()}' in lower_url):
            return VerificationResult(True, 'document_discovered_from_target_notice_scope', 0.84)

        # ZIP extracted files keep the source zip URL in url fragment.
        if '#zip/' in lower_url and any(x in lower_url for x in ['tender', 'notice', 'contract', 'procurement', 'download', 'attachment']):
            return VerificationResult(True, 'document_extracted_from_tender_zip', 0.82)

        keyword_hits = sum(1 for kw in self.tender_keywords if kw in text)
        if keyword_hits >= 2:
            return VerificationResult(True, f'tender_keywords_found:{keyword_hits}', min(0.70 + keyword_hits * 0.03, 0.95))

        if any(x in lower_url for x in ['tender', 'notice', 'contract', 'procurement', 'attachment', 'download', 'supplier', 'bid', 'rfp', 'itt']):
            return VerificationResult(True, 'document_url_has_tender_signal', 0.72)

        if any(x in lower_source for x in ['tender', 'notice', 'contract', 'procurement', 'supplier', 'bid', 'rfp', 'itt']):
            return VerificationResult(True, 'source_page_has_tender_signal', 0.68)

        return VerificationResult(False, 'not_enough_tender_document_signal', 0.30)

    async def _mistral_verify(self, *, url: str, filename: str, file_type: str, text: str, deterministic_reason: str) -> VerificationResult:
        prompt = f"""
You verify whether a downloaded file is a real tender/procurement document.
Return JSON only with keys: accepted (boolean), reason (string), confidence (0 to 1).
Reject schema files, API documentation samples, codelists, extension metadata, general website pages, JSON/TXT/XML payloads, static assets, and error pages.

URL: {url}
Filename: {filename}
File type: {file_type}
Deterministic signal: {deterministic_reason}

Extracted text preview:
{text}
""".strip()
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(
                    'https://api.mistral.ai/v1/chat/completions',
                    headers={'Authorization': f'Bearer {settings.mistral_api_key}', 'Content-Type': 'application/json'},
                    json={
                        'model': settings.mistral_model,
                        'messages': [
                            {'role': 'system', 'content': 'You are a strict JSON-only procurement document verifier.'},
                            {'role': 'user', 'content': prompt},
                        ],
                        'temperature': 0,
                    },
                )
                response.raise_for_status()
                content = response.json()['choices'][0]['message']['content']
                cleaned = content.strip().strip('`')
                if cleaned.lower().startswith('json'):
                    cleaned = cleaned[4:].strip()
                data = json.loads(cleaned)
                return VerificationResult(
                    accepted=bool(data.get('accepted')),
                    reason=str(data.get('reason') or 'mistral_verified'),
                    confidence=float(data.get('confidence') or 0.0),
                )
        except Exception as exc:
            return VerificationResult(True, f'mistral_failed_using_deterministic:{exc}', 0.70)
