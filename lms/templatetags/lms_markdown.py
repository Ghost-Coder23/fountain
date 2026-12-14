from bleach import clean
from bleach.sanitizer import ALLOWED_TAGS as BLEACH_ALLOWED_TAGS
from django import template
from django.utils.safestring import mark_safe
import markdown

register = template.Library()

ALLOWED_TAGS = set(BLEACH_ALLOWED_TAGS) | {
    "p", "br", "h2", "h3", "h4", "hr", "pre", "code", "blockquote",
    "ul", "ol", "li", "table", "thead", "tbody", "tr", "th", "td",
}
ALLOWED_ATTRIBUTES = {
    "a": ["href", "title"],
    "th": ["align"],
    "td": ["align"],
}


@register.filter
def render_markdown(value):
    """Render teacher-authored Markdown while stripping unsafe HTML."""
    if not value:
        return ""
    rendered = markdown.markdown(
        str(value),
        extensions=["extra", "sane_lists", "fenced_code"],
        output_format="html5",
    )
    safe_html = clean(
        rendered,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        protocols={"http", "https", "mailto"},
        strip=True,
    )
    return mark_safe(safe_html)
