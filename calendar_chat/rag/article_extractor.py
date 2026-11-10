from html.parser import HTMLParser
import unicodedata


class ArticleParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ('script','style','noscript','iframe','object'):
            self.skip += 1
        elif tag in ('p','div','br','h1','h2','h3','li'):
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in ('script','style','noscript','iframe','object'):
            self.skip = max(0,self.skip-1)

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def extract_article(content, kind):
    text = content.decode('utf-8', errors='strict')
    if kind == 'text/html':
        parser = ArticleParser()
        parser.feed(text)
        text = ' '.join(parser.parts)
    text = unicodedata.normalize('NFC', text)
    if len(text) > 1_000_000 or not text.strip():
        raise ValueError('Article empty or too large')
    return [{'page':None,'section':'Article','text':text}]
