"""Run the real WeChat script against a small, deterministic DOM in Node.

The HTML parser is html5lib. Layout is a fixed-width test double, so the
Playwright path remains the default for integration runs outside the sandbox.
"""
import json
from pathlib import Path
import subprocess

import html5lib

from x_reader.fetchers.browser import _WECHAT_ARTICLE_JS


def encode(node):
    children = [node.text] if node.text else []
    for child in node:
        children.append(encode(child))
        if child.tail:
            children.append(child.tail)
    return [node.tag, node.attrib, children]


class DOMPage:
    def set_content(self, html):
        tree = html5lib.parse(html, namespaceHTMLElements=False)
        script = Path(__file__).with_name('offline_dom.cjs').read_text()
        command = ['node', '-e', script + '\nrun(' + _WECHAT_ARTICLE_JS + ')']
        out = subprocess.run(command, input=json.dumps(encode(tree)), text=True, capture_output=True,
                             timeout=15)
        if out.returncode:
            raise RuntimeError(out.stderr)
        self.before, self.result, self.after = json.loads(out.stdout)
        self.current = self.before

    def evaluate(self, expression):
        if expression == _WECHAT_ARTICLE_JS:
            self.current = self.after
            return self.result
        if expression == '() => document.documentElement.outerHTML':
            return self.current
        raise ValueError(expression)
