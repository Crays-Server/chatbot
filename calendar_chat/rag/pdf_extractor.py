"""Bounded PDF worker. No OCR or active PDF content execution."""
from io import BytesIO
import json
import subprocess
import sys


def extract_pdf(content):
    process = subprocess.run([sys.executable,'-m','calendar_chat.rag.pdf_extractor'],
                             input=content,capture_output=True,timeout=30)
    if process.returncode or len(process.stdout) > 5_000_000:
        raise ValueError('PDF extraction failed')
    return json.loads(process.stdout)


def main():
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS,(512*1024*1024,512*1024*1024))
        resource.setrlimit(resource.RLIMIT_CPU,(20,20))
    except ImportError:
        pass  # Windows: timeout still applies; deployment container bounds memory.
    from pypdf import PdfReader
    content = sys.stdin.buffer.read(10*1024*1024+1)
    if len(content) > 10*1024*1024 or not content.startswith(b'%PDF-'):
        return 1
    reader = PdfReader(BytesIO(content),strict=True)
    if reader.is_encrypted or len(reader.pages) > 150:
        return 1
    pages=[]
    total=0
    for number,page in enumerate(reader.pages,1):
        text=page.extract_text() or ''
        total += len(text)
        if total > 1_000_000:
            return 1
        if text.strip():
            pages.append({'page':number,'section':None,'text':text})
    if not pages:
        return 1
    sys.stdout.buffer.write(json.dumps(pages,ensure_ascii=False).encode('utf-8'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
