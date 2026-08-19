from pymdownx.superfences import fence_div_format

AUTHOR = 'Isaac Park'
SITENAME = "Isaac's Tech Blog"
SITEURL = ""

PATH = "content"
OUTPUT_PATH = "docs"

TIMEZONE = 'Asia/Seoul'

# Markdown
# `markdown.extensions.extra` 를 풀어 쓰고 `fenced_code` 자리에 superfences 를 넣는다.
# superfences 는 ```mermaid 블록만 <div class="mermaid"> 로 통과시키고,
# 나머지 코드블록은 codehilite 설정(css_class="highlight")으로 그대로 하이라이팅한다.
MARKDOWN = {
    "extension_configs": {
        "markdown.extensions.meta": {},
        "markdown.extensions.tables": {},
        "markdown.extensions.footnotes": {},
        "markdown.extensions.attr_list": {},
        "markdown.extensions.def_list": {},
        "markdown.extensions.abbr": {},
        "markdown.extensions.md_in_html": {},
        "markdown.extensions.codehilite": {"css_class": "highlight"},
        # superfences 는 codehilite 가 아니라 pymdownx.highlight 설정을 따른다.
        # codehilite 의 기본값 guess_lang=True 를 그대로 재현해야 언어 표기가 없는
        # 기존 코드블록(``` 만 쓴 블록)의 하이라이팅이 바뀌지 않는다.
        "pymdownx.highlight": {
            "css_class": "highlight",
            "guess_lang": True,
        },
        "pymdownx.superfences": {
            "custom_fences": [
                {
                    "name": "mermaid",
                    "class": "mermaid",
                    "format": fence_div_format,
                }
            ]
        },
    },
    "output_format": "html5",
}


DEFAULT_LANG = 'ko'

# Feed generation is usually not desired when developing
FEED_ALL_ATOM = None
CATEGORY_FEED_ATOM = None
TRANSLATION_FEED_ATOM = None
AUTHOR_FEED_ATOM = None
AUTHOR_FEED_RSS = None

# Blogroll
LINKS = (
    ("Pelican", "https://getpelican.com/"),
    ("Python.org", "https://www.python.org/"),
    ("Jinja2", "https://palletsprojects.com/p/jinja/"),
    ("You can modify those links in your config file", "#"),
)

# Social widget
SOCIAL = (
    ("email", "is9117@me.com"),
    ("twitter", "https://x.com/i544c_park"),
    ("trophy", "https://solved.ac/profile/is9117")
)

PROFILE_IMAGE = "profile.jpeg"

DEFAULT_PAGINATION = 10

# Uncomment following line if you want document-relative URLs when developing
# RELATIVE_URLS = True

TEMPLATE_PAGES = {'robots.txt': 'robots.txt'}

EXTRA_PATH_METADATA = {
    "extras/CNAME": {"path": "CNAME"},
}

STATIC_PATHS = [
    'images',
    'extras/CNAME',
    'files'
]

SITEMAP = {
    "format": "xml",
    "priorities": {
        "articles": 0.6,
        "indexes": 0.5,
        "pages": 0.4,
    },
    "changefreqs": {
        "articles": "daily",
        "indexes": "daily",
        "pages": "daily",
    },
}
