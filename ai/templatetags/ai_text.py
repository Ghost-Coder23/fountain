"""Safe formatting for assistant answers."""
import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()

_BULLET = re.compile(r"^\s*[-*•]\s+(.*)")
_NUMBER = re.compile(r"^\s*\d+[.)]\s+(.*)")
_HEADING = re.compile(r"^\s*#{1,6}\s+(.*)")
_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def _inline(text):
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)


def _cells(line):
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


@register.filter
def ai_text(value):
    """Render the light markdown that AI providers reply with.

    The answer is escaped first, so it can never add its own markup.
    """
    lines = escape(str(value or "")).replace("\r\n", "\n").split("\n")
    html, paragraph, index = [], [], 0

    def flush():
        if paragraph:
            html.append("<p>" + "<br>".join(paragraph) + "</p>")
            paragraph.clear()

    while index < len(lines):
        line = lines[index]
        if "|" in line and index + 1 < len(lines) and "|" in lines[index + 1] and _TABLE_RULE.match(lines[index + 1]):
            flush()
            head = "".join(f"<th>{_inline(cell)}</th>" for cell in _cells(line))
            index += 2
            rows = []
            while index < len(lines) and "|" in lines[index]:
                rows.append("<tr>" + "".join(f"<td>{_inline(cell)}</td>" for cell in _cells(lines[index])) + "</tr>")
                index += 1
            html.append(
                '<div class="table-responsive"><table class="table"><thead><tr>'
                f"{head}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
            )
            continue
        for pattern, tag in ((_BULLET, "ul"), (_NUMBER, "ol")):
            if pattern.match(line):
                flush()
                items = []
                while index < len(lines) and pattern.match(lines[index]):
                    items.append(f"<li>{_inline(pattern.match(lines[index])[1])}</li>")
                    index += 1
                html.append(f"<{tag}>{''.join(items)}</{tag}>")
                break
        else:
            heading = _HEADING.match(line)
            if heading:
                flush()
                html.append(f"<h3>{_inline(heading[1])}</h3>")
            elif line.strip():
                paragraph.append(_inline(line))
            else:
                flush()
            index += 1
    flush()
    return mark_safe("".join(html))
