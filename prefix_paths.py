#!/usr/bin/env python3
"""After the Jekyll build: the site lives at leonardchau.com/Type-Elements/, but many page links are written
from the site root ("/machines/"). Prefix root links in the built HTML with the base path, so the Markdown
sources stay simple. Usage: prefix_paths.py <built site dir> /Type-Elements"""
import pathlib, re, sys
root, base = pathlib.Path(sys.argv[1]), sys.argv[2].rstrip('/')
pat = re.compile(r'''((?:href|src|action|content)=["'])/(?!/)(?!%s/)''' % re.escape(base.lstrip('/')))
n = 0
for f in root.rglob('*.html'):
    if f.is_relative_to(root / 'app'):
        continue                                   # the app uses relative links
    s = f.read_text(encoding='utf-8', errors='surrogateescape')
    t, k = pat.subn(r'\1' + base + '/', s)
    if k:
        f.write_text(t, encoding='utf-8', errors='surrogateescape'); n += k
print(f'prefix_paths: {n} links prefixed with {base}/')
