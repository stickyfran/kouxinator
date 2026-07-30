"""Middleware to minify HTML responses in production."""
import re
from django.conf import settings
from django.http import HttpResponse

# Pre-compiled regex patterns for minification
_RE_COLLAPSE_WS = re.compile(r'\n\s*\n')  # collapse multiple blank lines
_RE_LEADING_WS = re.compile(r'^\s+', re.MULTILINE)  # strip leading whitespace
_RE_BETWEEN_TAGS = re.compile(r'>\s+<')  # collapse spaces between HTML tags
# Preserve <pre>, <textarea>, <code>, <script> content
_RE_PRE_BLOCKS = re.compile(
    r'(<(pre|textarea|code|script)\b[^>]*>)(.*?)(</\2>)',
    re.DOTALL | re.IGNORECASE
)


class HtmlMinifyMiddleware:
    """Strips unnecessary whitespace from HTML responses.

    Reduces HTML payload ~15-25% before gzip. Only active when DEBUG=False.
    Preserves content inside <pre>, <textarea>, <code>, and <script> tags.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        # Only minify in production
        if settings.DEBUG:
            return response

        # Only process HTML responses with content
        if not isinstance(response, HttpResponse):
            return response

        content_type = response.get('Content-Type', '')
        if not content_type.startswith('text/html'):
            return response

        if not hasattr(response, 'content') or not response.content:
            return response

        try:
            content = response.content.decode('utf-8')
        except UnicodeDecodeError:
            return response

        # Protect <pre>, <textarea>, <code>, <script> blocks
        protected = {}

        def _protect(m):
            key = f'\x00PRE{len(protected)}\x00'
            protected[key] = m.group(0)
            return key

        content = _RE_PRE_BLOCKS.sub(_protect, content)

        # Minify
        content = _RE_LEADING_WS.sub('', content)
        content = _RE_COLLAPSE_WS.sub('\n', content)
        content = _RE_BETWEEN_TAGS.sub('><', content)

        # Restore protected blocks
        for key, value in protected.items():
            content = content.replace(key, value)

        response.content = content.encode('utf-8')
        # Update Content-Length if set
        if 'Content-Length' in response:
            response['Content-Length'] = str(len(response.content))

        return response
