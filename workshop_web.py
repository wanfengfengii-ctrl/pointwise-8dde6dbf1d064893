from dataclasses import dataclass, field
from html import escape
import json
from urllib.parse import urlencode

from workshop_db import BusinessError


@dataclass(frozen=True)
class Page:
    title: str
    body: str
    data: dict = field(default_factory=dict)
    status: int = 200


def h(value):
    return escape(str(value), quote=True)


def integer(fields, name, *, optional=False):
    value = fields.get(name)
    if optional and (value is None or value == ''):
        return None
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        try:
            value = int(value)
        except ValueError:
            pass
    if type(value) is not int or value < 1 or value > 2**63 - 1:
        raise BusinessError(422, 'invalid_integer', '请填写有效正整数。', field=name)
    return value


_TRUE_FLAGS = ('1', 'true', 'on', 'yes')


def boolean(fields, name, *, default=False):
    value = fields.get(name)
    if value is None or value == '':
        return default
    if value is True or (type(value) is int and value == 1):
        return True
    if value is False or (type(value) is int and value == 0):
        return False
    if isinstance(value, str) and value.lower() in _TRUE_FLAGS:
        return True
    if isinstance(value, str) and value.lower() in ('0', 'false', 'off', 'no'):
        return False
    raise BusinessError(422, 'invalid_boolean', '开关字段须填写 1 或 0。', field=name)


def url(path, **query):
    return path + ('?' + urlencode(query) if query else '')


def link(label, path, **query):
    return f'<a href="{h(url(path, **query))}">{h(label)}</a>'


def field_input(name, label, value='', *, kind='text', required=True):
    requirement = ' required' if required else ''
    return (f'<label>{h(label)}<input name="{h(name)}" type="{h(kind)}" '
            f'value="{h(value)}"{requirement}></label>')


def hidden(name, value):
    return f'<input type="hidden" name="{h(name)}" value="{h(value)}">'


def textarea(name, label, value='', *, rows=5):
    return (f'<label>{h(label)}<textarea name="{h(name)}" rows="{rows}" required>'
            f'{h(value)}</textarea></label>')


def form(action, content, label, *, method='post'):
    return (f'<form action="{h(action)}" method="{h(method)}">{content}'
            f'<button type="submit">{h(label)}</button></form>')


def identifier(label, element_id, value):
    return f'<p>{h(label)} <strong id="{h(element_id)}">{h(value)}</strong></p>'


def table(headers, rows):
    heading = ''.join(f'<th scope="col">{h(header)}</th>' for header in headers)
    body = ''.join('<tr>' + ''.join(f'<td>{h(cell)}</td>' for cell in row) + '</tr>' for row in rows)
    return f'<table><thead><tr>{heading}</tr></thead><tbody>{body}</tbody></table>'


def error_page(error):
    body = f'<p>{h(error)}</p>'
    if error.details:
        details = json.dumps(error.details, ensure_ascii=False, indent=2)
        body += f'<pre>{h(details)}</pre>'
    return Page('办理未完成', body, {
        'error': error.code, 'message': str(error), 'details': error.details,
    }, error.status)


_NAV = (
    ('登记', '/artwork'), ('改稿与发布', '/draft'), ('校样', '/proof'),
    ('签片', '/issue'), ('领片', '/pickup'), ('保护试压', '/press-run'), ('实覆', '/inspection'),
    ('验收状态', '/status'), ('交展', '/handover'), ('查档', '/archive'),
)


def render_page(page):
    navigation = ''.join(link(label, path) for label, path in _NAV)
    return f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{h(page.title)} · 松风作业台</title>
<style>
:root {{ color-scheme: light; font: 16px/1.55 system-ui, sans-serif; color: #243730; background: #f5f4ed; }}
body {{ margin: 0 auto; max-width: 68rem; padding: 1rem 1.25rem 3rem; }}
header {{ border-bottom: 1px solid #c5cfc3; padding-bottom: 1rem; }}
nav {{ display: flex; flex-wrap: wrap; gap: .35rem 1rem; margin-top: .6rem; }}
a {{ color: #175d4b; text-underline-offset: .15em; }}
main {{ padding-top: .75rem; }}
form {{ max-width: 38rem; margin: 1rem 0; padding: 1rem; border: 1px solid #c5cfc3; background: #fffefa; }}
label {{ display: block; margin-bottom: .8rem; }}
input, textarea {{ display: block; width: 100%; box-sizing: border-box; padding: .45rem; font: inherit; }}
button {{ padding: .45rem .85rem; font: inherit; color: white; background: #245b4d; border: 1px solid #245b4d; cursor: pointer; }}
table {{ border-collapse: collapse; background: #fffefa; }}
th, td {{ border: 1px solid #c5cfc3; padding: .5rem .75rem; text-align: left; white-space: pre-wrap; }}
th {{ background: #e5ece4; }}
pre {{ white-space: pre-wrap; overflow-wrap: anywhere; }}
</style></head><body><header>{link('松风作业台', '/')}<nav aria-label="工序">{navigation}</nav></header>
<main><h1>{h(page.title)}</h1>{page.body}</main></body></html>'''
