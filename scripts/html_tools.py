"""Small, dependency-free helpers for build-time content (never browser input)."""
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlsplit

def safe_url(value):
    value = str(value or '').strip()
    if not value or any(ord(char) < 32 for char in value):
        raise ValueError('Empty URL or control character in URL')
    parsed = urlsplit(value)
    if parsed.scheme in ('https', 'http') and parsed.netloc:
        return value
    if not parsed.scheme and not parsed.netloc and value.startswith('/') and not value.startswith('//') and '\\' not in value:
        return value
    raise ValueError(f'Unsupported URL: {value!r}')


class InlineHTML(HTMLParser):
    """Allowlisted rich text for authored descriptions; everything else is text."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.output = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        if tag not in ('b', 'strong', 'i', 'em', 'br', 'a'):
            return
        attributes = ''
        if tag == 'a':
            href = safe_url(dict(attrs).get('href', ''))
            attributes = f' href="{escape(href, quote=True)}" class="hover-link"'
        self.output.append(f'<{tag}{attributes}>')
        if tag != 'br':
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag != 'br':
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in self.stack:
            while self.stack:
                current = self.stack.pop()
                self.output.append(f'</{current}>')
                if current == tag:
                    break

    def handle_data(self, value):
        self.output.append(escape(value))


def rich_text(value):
    parser = InlineHTML()
    parser.feed(str(value))
    while parser.stack:
        parser.output.append(f'</{parser.stack.pop()}>')
    return ''.join(parser.output)
