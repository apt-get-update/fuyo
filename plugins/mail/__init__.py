# Mail: three panes (folders, list, message) at extension://mail/ (page.html), Vivaldi Mail-style.
# Invitations (text/calendar): Accept / Maybe / Decline mails the reply to the organizer and puts
# the event on (or takes it off) the CalDAV calendar chosen in Settings (else the first) of the account
# in Noctalia's config, the one its calendar panel shows. Without CalDAV the answer still goes by mail.
# The heavy lifting is done outside Falkon: mbsync copies the server to a Maildir, notmuch indexes
# it, msmtp sends; bin/mail-sync and two dinit user services (dinit/) keep it fresh and notify.
# This plugin only reads the Maildir, moves files between its folders, tags (read, flag) and
# sends; mail-sync then pushes the change to the server. Config (not in git): ~/.config/isyncrc,
# ~/.config/notmuch-config (database.path, user.name, user.primary_email/other_email = identities),
# ~/.config/msmtp/config. Sent mail is saved to Sent (the server does not keep a copy).
import base64
import datetime
import email
import email.policy
import hashlib
import html
import json
import mimetypes
import os
import re
import socket
import subprocess
import threading
import time
import tomllib
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zoneinfo
from email.message import EmailMessage
from email.utils import formataddr, formatdate, getaddresses, make_msgid, parsedate_to_datetime
from urllib.parse import unquote, urljoin

import Falkon
from PySide6 import QtCore
from PySide6.QtCore import QBuffer, QEventLoop, QIODevice, QObject, QProcess, QTimer, QUrl, QUrlQuery, Slot
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWebEngineCore import QWebEngineScript, QWebEngineUrlRequestJob
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QInputDialog, QLabel, QLineEdit, QMessageBox, QPlainTextEdit)

PAGE = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'page.html')
LOOK = os.path.expanduser('~/.local/share/startpage')  # Noctalia colours, as the start page
ENV = dict(os.environ, NOTMUCH_CONFIG=os.environ.get('NOTMUCH_CONFIG', os.path.expanduser('~/.config/notmuch-config')))
SYNC = os.path.expanduser('~/bin/mail-sync')
SETUP = os.path.expanduser('~/bin/mail-setup')
CACHE = os.path.expanduser('~/.cache/falkon-mail')
ORDER = ['INBOX', 'Drafts', 'Sent', 'Archives', 'Spam', 'Junk', 'Trash']  # first in the folder list
LIMIT = 80  # messages per list page
KEEP = 'not folder:Trash and not folder:Spam and not folder:Junk'
VIEWS = {':all': KEEP, ':unread': 'tag:unread and ' + KEEP}  # as Vivaldi's: every folder but Trash and spam


def nm(*args, data=None):
    """notmuch output. Write commands wait while mail-sync holds the database lock."""
    for _ in range(25):
        p = subprocess.run(['notmuch', *args], input=data, capture_output=True, env=ENV)
        if p.returncode == 0:
            return p.stdout.decode()
        if b'lock' not in p.stderr:
            raise RuntimeError(p.stderr.decode().strip() or 'notmuch failed')
        time.sleep(0.2)
    raise RuntimeError('notmuch: database busy')


def quote(s):
    return '"%s"' % s.replace('"', '""')


def setting(key, default):
    """A mail setting (Settings in Falkon's extensions list), kept in notmuch's config, section
    [mail], where mail-sync reads them too: notify, calendar."""
    return nm('config', 'get', 'mail.' + key).strip() or default


def load_account():
    """The account from notmuch's config; ROOT is '' until there is one (mail-setup, Settings)."""
    global ROOT, NAME, ME
    ROOT = nm('config', 'get', 'database.path').strip()
    NAME = nm('config', 'get', 'user.name').strip()
    ME = [a for a in nm('config', 'get', 'user.primary_email').split() + nm('config', 'get', 'user.other_email').split() if a]


load_account()


# --- Maildir --------------------------------------------------------------------------------

def folders():
    """[{name, depth, unread, special}], special folders first, subfolders under their parent."""
    names = []
    for path, dirs, _ in os.walk(ROOT):
        dirs[:] = [d for d in dirs if not d.startswith('.') and d not in ('cur', 'new', 'tmp')]
        if os.path.isdir(os.path.join(path, 'cur')):
            names.append(os.path.relpath(path, ROOT))
    rank = lambda n: (ORDER.index(n.split('/')[0]) if n.split('/')[0] in ORDER else len(ORDER), n.lower())
    names.sort(key=rank)
    counts = nm('count', '--batch', data=''.join('folder:%s and tag:unread\n' % quote(n) for n in names).encode()).split()
    return [{'name': n, 'depth': n.count('/'), 'unread': int(c), 'special': n.split('/')[0] in ORDER} for n, c in zip(names, counts)]


def new_folder(name):
    """An empty folder here; the next sync creates it on the server (mbsync Create Both)."""
    parts = name.split('/')
    if any(not p or p.startswith('.') or p in ('cur', 'new', 'tmp') or set(p) & set('*%\\') for p in parts):
        raise RuntimeError('Not a folder name: ' + name)
    path = os.path.join(ROOT, name)
    if os.path.lexists(path):  # also a folder deleted but not synced yet: its old sync state must not come back
        raise RuntimeError(name + ' exists')
    for sub in ('cur', 'new', 'tmp'):
        os.makedirs(os.path.join(path, sub))


def undeletable(name):
    """Why the folder must stay ('' when it may go): a special folder, mail in it, subfolders."""
    if name in ORDER or name.startswith(':'):
        return 'it is a special folder'
    path = os.path.join(ROOT, name)
    if not os.path.isdir(os.path.join(path, 'cur')):
        return 'it is not a folder'
    for d in os.listdir(path):
        if d in ('cur', 'new', 'tmp'):
            if os.listdir(os.path.join(path, d)):
                return 'it has mail'
        elif not d.startswith('.') and os.path.isdir(os.path.join(path, d)):
            return 'it has subfolders'
    return ''


def delete_folder(name):
    """Removes an empty folder's cur/ new/ tmp/: mbsync then deletes it here and on the server,
    and never deletes a mailbox that is not empty (Remove Both, its own safety rule)."""
    why = undeletable(name)
    if why:
        raise RuntimeError('%s stays: %s' % (name, why))
    for sub in ('tmp', 'new', 'cur'):  # rmdir fails on anything not empty: nothing else is removed
        os.rmdir(os.path.join(ROOT, name, sub))


def scope(folder):
    """notmuch query of a folder, or of a view (All mail, Unread)."""
    return VIEWS.get(folder) or 'folder:' + quote(folder)


def files(mid, folder=''):
    """Files of a message, those in `folder` only when given."""
    out = json.loads(nm('search', '--format=json', '--output=files', 'id:' + quote(mid)))
    if folder:
        out = [f for f in out if os.path.dirname(os.path.dirname(f)) == os.path.join(ROOT, folder)]
    return out


def locate(mid, folder=''):
    """A file of the message, in `folder` when it has one there."""
    found = files(mid, folder) or files(mid)
    if not found:
        raise RuntimeError('message not found (moved or deleted?)')
    return found[0]


def parse(mid, folder='', path=None):
    with open(path or locate(mid, folder), 'rb') as f:
        return email.message_from_binary_file(f, policy=email.policy.default)


def move(mid, src, dest):
    """Move the message's files from folder src to dest (mbsync's UID dropped from the name),
    or delete them when dest is ''."""
    for path in files(mid, src):
        if not dest:
            os.remove(path)
            continue
        sub = os.path.basename(os.path.dirname(path))
        os.rename(path, os.path.join(ROOT, dest, sub, re.sub(r',U=\d+', '', os.path.basename(path))))


def sent_folder():
    """The server's own sent folder when it has one under another name, else Sent."""
    for name in ('Sent', 'Sent Items', 'Sent Messages', 'Sent Mail', 'INBOX/Sent', 'INBOX.Sent'):
        if os.path.isdir(os.path.join(ROOT, name, 'cur')):
            return name
    return 'Sent'


def deliver(folder, data, flags='S'):
    """Write a message into a folder, made when missing (mbsync then makes it on the server)."""
    name = '%d.%d_%d.%s:2,%s' % (time.time(), os.getpid(), time.monotonic_ns() % 10**9, socket.gethostname(), flags)
    tmp = os.path.join(ROOT, folder, 'tmp', name)  # Maildir: whole in tmp/, then into cur/
    for sub in ('cur', 'new', 'tmp'):
        os.makedirs(os.path.join(ROOT, folder, sub), exist_ok=True)
    with open(tmp, 'wb') as f:
        f.write(data)
    os.rename(tmp, os.path.join(ROOT, folder, 'cur', name))


# --- Messages -------------------------------------------------------------------------------

def when(ts):
    t, now = time.localtime(ts), time.localtime()
    if t[:3] == now[:3]:
        return time.strftime('%H:%M', t)
    return time.strftime('%d/%m' if t.tm_year == now.tm_year else '%d/%m/%Y', t)


def who(header):
    pairs = getaddresses([header or ''])
    return ', '.join(n or a for n, a in pairs) if pairs else ''


def dmarc_domain(path):
    """The From domain when DMARC passed, else ''. Trusted: the first Authentication-Results with a
    DMARC result, the one the receiving server (Infomaniak) puts above anything the sender wrote."""
    try:
        with open(path, 'rb') as f:
            head = re.split(rb'\r?\n\r?\n', f.read(65536), maxsplit=1)[0]
    except OSError:
        return ''
    msg = email.message_from_bytes(head + b'\n\n')
    frm = getaddresses([str(msg.get('From', ''))])
    frm = frm[0][1].rpartition('@')[2].lower() if frm else ''
    for ar in msg.get_all('Authentication-Results', []):
        m = re.search(r'\bdmarc=(\w+).*?header\.from=([\w.-]+)', ' '.join(str(ar).split()))
        if m:
            return frm if m.group(1) == 'pass' and m.group(2).lower() == frm else ''
    return ''


DNS = ['']  # the DNS server that answered last


def txt(name):
    """TXT records of a name, asked of the system's resolver (plain DNS over UDP, no library)."""
    with open('/etc/resolv.conf') as f:
        servers = [l.split()[1] for l in f if l.split()[:1] == ['nameserver']] or ['127.0.0.1']
    qid = os.urandom(2)
    q = qid + bytes.fromhex('0100000100000000 0000'.replace(' ', '')) + b''.join(
        bytes([len(p)]) + p.encode('idna') for p in name.split('.')) + bytes.fromhex('00 0010 0001'.replace(' ', ''))
    servers.sort(key=lambda ns: ns != DNS[0])  # the one that answered last time first
    for ns in servers:  # the first that answers
        s = socket.socket(socket.AF_INET6 if ':' in ns else socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(3)
        try:
            s.sendto(q, (ns, 53))
            r = s.recv(4096)
            DNS[0] = ns
            break
        except OSError:
            continue
        finally:
            s.close()
    else:
        raise OSError('no DNS server answers')
    if r[:2] != qid:
        return []

    def skip(i):  # past a name, plain or compressed
        while r[i] and r[i] < 192:
            i += r[i] + 1
        return i + (2 if r[i] else 1)

    out, i = [], skip(12) + 4
    for _ in range(int.from_bytes(r[6:8], 'big')):
        i = skip(i)
        typ, size = int.from_bytes(r[i:i + 2], 'big'), int.from_bytes(r[i + 8:i + 10], 'big')
        i += 10
        if typ == 16:  # TXT: length-prefixed strings, joined
            rd, j, parts = r[i:i + size], 0, []
            while j < len(rd):
                parts.append(rd[j + 1:j + 1 + rd[j]])
                j += 1 + rd[j]
            out.append(b''.join(parts).decode(errors='replace'))
        i += size
    return out


def bimi(domain):
    """{'logo': bool, 'cert': bool} of a domain's BIMI record (its logo, a certificate listed for it);
    asked once a week, the logo kept in CACHE/bimi."""
    base = os.path.join(CACHE, 'bimi', domain)
    try:
        if time.time() - os.path.getmtime(base + '.txt') < 7 * 86400:
            with open(base + '.txt') as f:
                state = f.read().strip()
            return {'logo': state != 'none', 'cert': state == 'cert'}
    except OSError:
        pass
    os.makedirs(os.path.dirname(base), exist_ok=True)
    rec = ''
    for d in dict.fromkeys((domain, '.'.join(domain.split('.')[-2:]))):  # the domain, then its organisation's
        rec = next((t for t in txt('default._bimi.' + d) if t.replace(' ', '').startswith('v=BIMI1')), '')
        if rec:
            break
    tags = dict(t.strip().split('=', 1) for t in rec.split(';') if '=' in t)
    logo, url = False, tags.get('l', '').strip()
    if url.startswith('https://'):
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                svg = r.read(65537)
            if len(svg) <= 65536 and b'<svg' in svg[:4096]:
                with open(base + '.svg', 'wb') as f:
                    f.write(svg)
                logo = True
        except (OSError, ValueError):
            pass
    if not logo and os.path.exists(base + '.svg'):
        os.remove(base + '.svg')
    cert = logo and tags.get('a', '').strip().startswith('https://')
    with open(base + '.txt', 'w') as f:
        f.write('cert' if cert else 'logo' if logo else 'none')
    return {'logo': logo, 'cert': cert}


def flatten(x, out):
    if isinstance(x, dict) and 'id' in x:
        out.append(x)
    elif isinstance(x, list):
        for y in x:
            flatten(y, out)
    return out


OPERATORS = {'and', 'or', 'not', 'xor', 'near', 'adj'}


def prefixed(search):
    """Search as you type: words, plain or after from:/to:/subject:, match word starts (word*).
    Quoted phrases, operators and other notmuch syntax pass as typed."""
    return ' '.join(t + '*' if re.fullmatch(r'(?:(?:from|to|subject):)?\w{2,}', t) and t.lower() not in OPERATORS else t
                    for t in re.findall(r'"[^"]*"?|\S+', search))


def listing(folder, search, offset):
    q = ' and '.join(x for x in (scope(folder) if folder else '', '(%s)' % prefixed(search) if search else '') if x) or '*'
    ids = json.loads(nm('search', '--format=json', '--output=messages', '--sort=newest-first',
                        '--limit=%d' % LIMIT, '--offset=%d' % offset, q))
    if not ids:
        return {'items': [], 'more': False}
    shown = flatten(json.loads(nm('show', '--format=json', '--body=false', '--entire-thread=false',
                                  ' or '.join('id:' + quote(i) for i in ids))), [])
    by_id = {m['id']: m for m in shown}
    items = []
    for i in ids:
        m = by_id.get(i)
        if not m:
            continue
        h, tags = m.get('headers', {}), m.get('tags', [])
        sent = folder.split('/')[0] in ('Sent', 'Drafts')
        pairs = getaddresses([h.get('To' if sent else 'From') or ''])
        items.append({'id': i, 'who': who(h.get('To') if sent else h.get('From')), 'subject': h.get('Subject', ''),
                      'addr': pairs[0][1].lower() if pairs else '',
                      'dmarc': '' if sent or not m.get('filename') else dmarc_domain(m['filename'][0]),
                      'date': when(m.get('timestamp', 0)), 'unread': 'unread' in tags, 'flagged': 'flagged' in tags,
                      'att': 'attachment' in tags, 'replied': 'replied' in tags, 'passed': 'passed' in tags})
    return {'items': items, 'more': len(ids) == LIMIT}


SAFELINK = re.compile(r'https?://[a-z0-9.-]+\.safelinks\.protection\.outlook\.com/\?url=([^&"\'\s<>]+)[^"\'\s<>]*', re.I)


def unwrap(s, in_html=False):
    """Outlook SafeLinks back to the real link (Microsoft's redirect wraps every URL)."""
    real = lambda m: unquote(m.group(1))
    return SAFELINK.sub((lambda m: html.escape(real(m))) if in_html else real, s) if s else s


def text_of(html_src):
    """Plain text of an HTML body, for quoting."""
    s = re.sub(r'(?is)<(script|style|head).*?</\1>', '', html_src)
    s = re.sub(r'(?i)<br\s*/?>|</(p|div|tr|li|h\d)>', '\n', s)
    s = html.unescape(re.sub(r'<[^>]+>', '', s))
    return re.sub(r'\n{3,}', '\n\n', re.sub(r'[ \t\xa0]+', ' ', s)).strip()


def content(part):
    """Text of a part; an unknown charset (unknown-8bit…) is read as UTF-8, bad bytes replaced."""
    try:
        return part.get_content()
    except (LookupError, UnicodeError):
        return (part.get_payload(decode=True) or b'').decode('utf-8', 'replace')


def payload(part):
    """Bytes of an attachment; a forwarded mail (message/rfc822) is a message, not a payload."""
    if part.get_content_maintype() == 'message' and part.is_multipart():
        return part.get_payload(0).as_bytes()
    return part.get_payload(decode=True) or b''


def body_text(msg):
    part = msg.get_body(('plain', 'html'))
    if part is None:
        return ''
    text = content(part)
    return unwrap(text if part.get_content_subtype() == 'plain' else text_of(text))


def attachments(msg):
    """Attachments, without the images the HTML body shows itself (cid:)."""
    body = msg.get_body(('html',))
    used = set(re.findall(r'cid:([^"\'\s)>]+)', content(body))) if body is not None else set()
    return [p for p in msg.iter_attachments() if (p.get('Content-ID') or '').strip('<> ') not in used]


def read(mid, folder):
    path = locate(mid, folder)
    msg = parse(mid, path=path)
    part = msg.get_body(('html', 'plain'))
    page, text, remote = None, None, False
    if part is not None and part.get_content_subtype() == 'html':
        page = content(part)
        cids = {}  # inline images (cid:) as data URIs
        for p in msg.walk():
            cid = (p.get('Content-ID') or '').strip('<> ')
            if cid and p.get_content_maintype() == 'image':
                cids[cid] = 'data:%s;base64,%s' % (p.get_content_type(), base64.b64encode(p.get_content()).decode())
        page = re.sub(r'cid:([^"\'\s)>]+)', lambda m: cids.get(m.group(1), m.group(0)), page)
        page = unwrap(page, in_html=True)
        alt = msg.get_body(('plain',))
        text = unwrap(content(alt)) if alt is not None else text_of(page)  # the "Text" view
        remote = bool(re.search(r'''(?i)(src|background)\s*=\s*["']?\s*(https?:)?//|url\(\s*["']?\s*(https?:)?//''', page))
    elif part is not None:
        text = unwrap(content(part))
    date = ''
    try:
        date = parsedate_to_datetime(msg['Date']).astimezone().strftime('%d/%m/%Y %H:%M')
    except (TypeError, ValueError):
        pass
    tags = json.loads(nm('search', '--format=json', '--output=tags', 'id:' + quote(mid)))
    if 'unread' in tags:
        nm('tag', '-unread', '--', 'id:' + quote(mid))
    people = lambda k: [[n, a] for n, a in getaddresses(msg.get_all(k, [])) if a]
    frm = getaddresses([str(msg['From'] or '')])
    return {'dmarc': dmarc_domain(path), 'addr': frm[0][1].lower() if frm else '', 'invite': invite(msg), 'id': mid, 'folder': os.path.relpath(os.path.dirname(os.path.dirname(path)), ROOT), 'subject': msg['Subject'] or '',
            'from': people('From'), 'to': people('To'), 'cc': people('Cc'), 'date': date, 'html': page, 'text': text, 'remote': remote,
            'flagged': 'flagged' in tags,
            'atts': [{'n': n, 'name': p.get_filename() or 'attachment', 'size': len(payload(p))}
                     for n, p in enumerate(attachments(msg))]}


def mine(msg):
    """My address the message was sent to (reply from the same alias), else the primary one.
    A plus address of mine (info+shop@ when info@ or info+x@ is mine) counts as mine too."""
    base = lambda a: re.sub(r'\+[^@]*@', '@', a.lower())
    lower, bases = {a.lower(): a for a in ME}, {base(a) for a in ME}
    for _, a in getaddresses(msg.get_all('To', []) + msg.get_all('Cc', []) + msg.get_all('Delivered-To', [])):
        if a.lower() in lower:
            return lower[a.lower()]
        if base(a) in bases:
            return a
    return ME[0]


def draft(kind, mid, folder):
    """Fields of a new mail, a reply ('reply', 'all') or a forward ('forward')."""
    if not mid:
        return {'from': ME[0], 'to': '', 'cc': '', 'subject': '', 'body': '', 'irt': '', 'refs': '', 'fwd': None}
    msg = parse(mid, folder)
    subject, text = msg['Subject'] or '', body_text(msg)
    out = {'from': mine(msg), 'to': '', 'cc': '', 'irt': '', 'refs': '', 'fwd': None}
    if kind == 'forward':
        out['subject'] = subject if re.match(r'(?i)fwd?:', subject) else 'Fwd: ' + subject
        head = '\n'.join('%s: %s' % (k, msg[k]) for k in ('From', 'Date', 'Subject', 'To', 'Cc') if msg[k])
        out['body'] = '\n\n---------- Forwarded message ----------\n%s\n\n%s' % (head, text)
        out['fwd'] = {'id': mid, 'folder': folder, 'names': [p.get_filename() or 'attachment' for p in attachments(msg)]}
        return out
    out['subject'] = subject if re.match(r'(?i)re:', subject) else 'Re: ' + subject
    out['to'] = str(msg['Reply-To'] or msg['From'] or '')
    if kind == 'all':
        skip = {a.lower() for a in ME} | {a.lower() for _, a in getaddresses([out['to']])}
        out['cc'] = ', '.join(formataddr((n, a)) for n, a in getaddresses(msg.get_all('To', []) + msg.get_all('Cc', []))
                              if a and a.lower() not in skip)
    out['irt'] = msg['Message-ID'] or ''
    out['refs'] = ' '.join(x for x in ((msg['References'] or '').strip(), out['irt']) if x)
    out['body'] = '\n\nOn %s, %s wrote:\n%s' % (msg['Date'] or '', who(msg['From']),
                                                 '\n'.join('> ' + l for l in text.splitlines()))
    return out


def build(f):
    m = EmailMessage()
    m['From'] = formataddr((NAME, f['from']))
    for k in ('to', 'cc', 'bcc'):
        if f.get(k, '').strip():
            m[k.capitalize()] = f[k]
    m['Subject'] = f.get('subject', '')
    m['Date'] = formatdate(localtime=True)
    m['Message-ID'] = make_msgid(domain=f['from'].split('@')[-1])
    if f.get('irt'):
        m['In-Reply-To'] = f['irt']
        m['References'] = f.get('refs') or f['irt']
    m.set_content(f.get('body', ''))
    for path in f.get('files', []):
        mime = (mimetypes.guess_type(path)[0] or 'application/octet-stream').split('/')
        with open(path, 'rb') as fh:
            m.add_attachment(fh.read(), maintype=mime[0], subtype=mime[1], filename=os.path.basename(path))
    if f.get('fwd'):
        for p in attachments(parse(f['fwd']['id'], f['fwd']['folder'])):
            if p.get_content_maintype() == 'message' and p.is_multipart():  # a forwarded mail stays a mail
                m.add_attachment(p.get_payload(0), filename=p.get_filename() or 'attachment')
                continue
            m.add_attachment(payload(p), maintype=p.get_content_maintype(),
                             subtype=p.get_content_subtype(), filename=p.get_filename() or 'attachment')
    return m


def unread():
    return int(nm('count', 'folder:INBOX and tag:unread').strip() or 0)


# --- Invitations: iTIP (RFC 5546) over mail, the event on the CalDAV calendar ---------------

NOCTALIA = [os.path.expanduser(p) for p in ('~/.config/noctalia/config.toml', '~/.local/state/noctalia/settings.toml')]
WINDOWS_TZ = {'Romance Standard Time': 'Europe/Paris', 'W. Europe Standard Time': 'Europe/Berlin',
              'Central Europe Standard Time': 'Europe/Budapest', 'Central European Standard Time': 'Europe/Warsaw',
              'GMT Standard Time': 'Europe/London', 'Greenwich Standard Time': 'Atlantic/Reykjavik',
              'E. Europe Standard Time': 'Europe/Chisinau', 'FLE Standard Time': 'Europe/Kyiv', 'GTB Standard Time': 'Europe/Bucharest',
              'Eastern Standard Time': 'America/New_York', 'Pacific Standard Time': 'America/Los_Angeles'}
ANSWERS = {'ACCEPTED': 'Accepted', 'TENTATIVE': 'Tentative', 'DECLINED': 'Declined'}
NS = {'d': 'DAV:', 'c': 'urn:ietf:params:xml:ns:caldav'}


def ics_walk(text):
    """(components open around the line, line, NAME, [(param, value)], value) for each unfolded line.
    BEGIN and END lines of a component come with the components around it."""
    stack = []
    for line in re.sub(r'\r?\n[ \t]', '', text).splitlines():
        quoted, head, value = False, line, ''
        for i, c in enumerate(line):
            if c == '"':
                quoted = not quoted
            elif c == ':' and not quoted:
                head, value = line[:i], line[i + 1:]
                break
        parts = re.findall(r'(?:[^;"]|"[^"]*")+', head) or ['']
        params = [tuple(p.split('=', 1)) if '=' in p else (p, '') for p in parts[1:]]
        name = parts[0].upper()
        if name == 'END' and stack:
            stack.pop()
        yield tuple(stack), line, name, params, value
        if name == 'BEGIN':
            stack.append(value.upper())


def ics_fold(lines):
    """Lines of at most 75 bytes (RFC 5545), CRLF ended."""
    out = []
    for line in lines:
        b = line.encode()
        while len(b) > 75:
            cut = 75
            while (b[cut] & 0xC0) == 0x80:  # not inside a UTF-8 character
                cut -= 1
            out.append(b[:cut].decode())
            b = b' ' + b[cut:]
        out.append(b.decode())
    return '\r\n'.join(out) + '\r\n'


def unescape(s):
    return re.sub(r'\\([\\;,nN])', lambda m: '\n' if m.group(1) in 'nN' else m.group(1), s or '')


def address(value):
    return re.sub(r'(?i)^mailto:', '', value).strip()


def calendar_text(msg):
    for p in msg.walk():
        if p.get_content_type() in ('text/calendar', 'application/ics'):
            c = content(p) if p.get_content_maintype() == 'text' else p.get_content()
            return c if isinstance(c, str) else c.decode('utf-8', 'replace')
    return None


def event(text):
    """METHOD and the first VEVENT: {NAME: (params dict, value)}, its attendees in 'ATTENDEE'."""
    method, ev, done = '', None, False
    for stack, _, name, params, value in ics_walk(text):
        if stack == ('VCALENDAR',) and name == 'METHOD':
            method = value.strip().upper()
        elif stack == ('VCALENDAR',) and name == 'END' and value.upper() == 'VEVENT':
            done = True
        elif stack == ('VCALENDAR', 'VEVENT') and not done and name not in ('BEGIN', 'END'):
            if ev is None:
                ev = {'ATTENDEE': []}
            if name == 'ATTENDEE':
                ev['ATTENDEE'].append((dict(params), value))
            else:
                ev.setdefault(name, (dict(params), value))
    return method or 'PUBLISH', ev


def ics_time(params, value):
    v = value.strip()
    if params.get('VALUE', '').upper() == 'DATE' or len(v) == 8:
        return datetime.date(int(v[:4]), int(v[4:6]), int(v[6:8]))
    t = datetime.datetime.strptime(v[:15], '%Y%m%dT%H%M%S')
    if v.endswith('Z'):
        return t.replace(tzinfo=datetime.timezone.utc).astimezone()
    tz = params.get('TZID', '').strip('"')
    try:
        return t.replace(tzinfo=zoneinfo.ZoneInfo(WINDOWS_TZ.get(tz, tz))).astimezone()
    except (ValueError, zoneinfo.ZoneInfoNotFoundError):
        return t.astimezone()  # unknown zone: taken as local time


def span(ev):
    start = ics_time(*ev['DTSTART'])
    end = ics_time(*ev['DTEND']) if 'DTEND' in ev else None
    if not isinstance(start, datetime.datetime):
        return start.strftime('%a %d/%m/%Y') + ', all day'
    out = start.strftime('%a %d/%m/%Y %H:%M')
    if isinstance(end, datetime.datetime):
        out += ' – ' + end.strftime('%H:%M' if end.date() == start.date() else '%a %d/%m/%Y %H:%M')
    return out


def me_in(ev, msg):
    """My address among the attendees and my answer, else the address the mail came to."""
    lower = {a.lower() for a in ME}
    for params, value in ev['ATTENDEE']:
        if address(value).lower() in lower:
            return address(value), params.get('PARTSTAT', 'NEEDS-ACTION').upper()
    return mine(msg), 'NEEDS-ACTION'


def invite(msg):
    """The invitation card of a mail, or None."""
    text = calendar_text(msg)
    if not text:
        return None
    try:
        method, ev = event(text)
        if not ev or 'DTSTART' not in ev:
            return None
        _, answer = me_in(ev, msg)
        org = ev.get('ORGANIZER', ({}, ''))
        replies = [[p.get('CN', '').strip('"') or address(v), p.get('PARTSTAT', '').upper()] for p, v in ev['ATTENDEE']]
        return {'method': method, 'summary': unescape(ev.get('SUMMARY', ({}, ''))[1]), 'when': span(ev),
                'where': unescape(ev.get('LOCATION', ({}, ''))[1]), 'answer': answer, 'replies': replies,
                'organizer': org[0].get('CN', '').strip('"') or address(org[1])}
    except (ValueError, KeyError, IndexError) as e:
        return {'error': 'Unreadable invitation: %s' % e}


def with_answer(text, me, answer):
    """The event as the calendar keeps it: no METHOD, my attendee line with my answer."""
    out, found = [], False
    for stack, line, name, params, value in ics_walk(text):
        if stack == ('VCALENDAR',) and name == 'METHOD':
            continue
        if stack == ('VCALENDAR', 'VEVENT') and name == 'ATTENDEE' and address(value).lower() == me.lower():
            params = [(k, v) for k, v in params if k.upper() not in ('PARTSTAT', 'RSVP')] + [('PARTSTAT', answer)]
            line, found = ';'.join([name] + ['%s=%s' % p for p in params]) + ':' + value, True
        if stack == ('VCALENDAR',) and name == 'END' and value.upper() == 'VEVENT' and not found:
            out.append('ATTENDEE;PARTSTAT=%s;CN="%s":mailto:%s' % (answer, NAME, me))
            found = True
        out.append(line)
    return ics_fold(out)


def reply_ics(text, me, answer):
    """METHOD:REPLY for the organizer: the event's key lines and my answer (RFC 5546 3.2.3)."""
    keep = ('UID', 'SEQUENCE', 'RECURRENCE-ID', 'DTSTART', 'DTEND', 'DURATION', 'SUMMARY', 'ORGANIZER')
    zones, lines, done = [], [], False
    for stack, line, name, _, value in ics_walk(text):
        if 'VTIMEZONE' in stack or (name in ('BEGIN', 'END') and value.upper() == 'VTIMEZONE'):
            zones.append(line)
        elif stack == ('VCALENDAR',) and name == 'END' and value.upper() == 'VEVENT':
            done = True
        elif stack == ('VCALENDAR', 'VEVENT') and not done and name in keep:
            lines.append(line)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    return ics_fold(['BEGIN:VCALENDAR', 'PRODID:-//Falkon mail//EN', 'VERSION:2.0', 'METHOD:REPLY'] + zones
                    + ['BEGIN:VEVENT'] + lines + ['DTSTAMP:' + stamp,
                       'ATTENDEE;PARTSTAT=%s;CN="%s":mailto:%s' % (answer, NAME, me), 'END:VEVENT', 'END:VCALENDAR'])


def reply_mail(msg, text, answer):
    _, ev = event(text)
    me, _ = me_in(ev, msg)
    word, summary = ANSWERS[answer], unescape(ev.get('SUMMARY', ({}, ''))[1])
    m = EmailMessage()
    m['From'] = formataddr((NAME, me))
    if 'ORGANIZER' not in ev:
        raise RuntimeError('The invitation names no organizer to answer')
    m['To'] = address(ev['ORGANIZER'][1])
    m['Subject'] = '%s: %s' % (word, summary)
    m['Date'] = formatdate(localtime=True)
    m['Message-ID'] = make_msgid(domain=me.split('@')[-1])
    if msg['Message-ID']:
        m['In-Reply-To'] = m['References'] = msg['Message-ID']
    m.set_content('%s: %s\n%s\n' % (word, summary, span(ev)))
    m.add_alternative(reply_ics(text, me, answer), subtype='calendar', params={'method': 'REPLY'})
    return m


class NoCalendar(RuntimeError):
    """No CalDAV account: invitations are still answered by mail."""


def account():
    """Server, login and password of the CalDAV account in Noctalia's config (GUI state on top)."""
    accounts = {}
    for path in NOCTALIA:
        try:
            with open(path, 'rb') as f:
                data = tomllib.load(f)
        except (OSError, tomllib.TOMLDecodeError):
            continue
        for name, a in data.get('calendar', {}).get('account', {}).items():
            accounts.setdefault(name, {}).update(a)
    a = next((a for a in accounts.values() if a.get('type') == 'caldav'), None)
    if not a or not a.get('password_file'):
        raise NoCalendar('No CalDAV account with a password_file in the Noctalia config')
    with open(os.path.expanduser(a['password_file'])) as f:
        return a['server_url'].rstrip('/'), a['username'], f.read().strip()


def dav(method, path, body=None, headers=None):
    server, user, password = account()
    url = urljoin(server + '/', path)  # hrefs are paths from the host root, '' is the server URL
    req = urllib.request.Request(url, data=body.encode() if isinstance(body, str) else body, method=method,
                                 headers=dict(headers or {}))
    req.add_header('Authorization', 'Basic ' + base64.b64encode(('%s:%s' % (user, password)).encode()).decode())
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except OSError as e:
        raise RuntimeError('Calendar server unreachable: %s' % e)


def dav_xml(method, path, body, depth):
    status, data = dav(method, path, body, {'Depth': depth, 'Content-Type': 'application/xml; charset=utf-8'})
    if status != 207:
        raise RuntimeError('Calendar server: %s %s gave %d' % (method, path, status))
    return ET.fromstring(data)


_calendar = {}


def calendars():
    """{display name: path} of the account's calendars: principal, its calendar home, its calendars."""
    prop = '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop>%s</d:prop></d:propfind>'
    principal = dav_xml('PROPFIND', '', prop % '<d:current-user-principal/>', '0').findtext(
        './/d:current-user-principal/d:href', '', NS) or ''
    home = dav_xml('PROPFIND', principal, prop % '<c:calendar-home-set/>', '0').findtext(
        './/c:calendar-home-set/d:href', '', NS) or principal
    out = {}
    for r in dav_xml('PROPFIND', home, prop % '<d:displayname/><d:resourcetype/>', '1').findall('d:response', NS):
        if r.find('.//d:resourcetype/c:calendar', NS) is not None:  # not the home, not address books
            href = r.findtext('d:href', '', NS)
            out[r.findtext('.//d:displayname', '', NS) or href.rstrip('/').rsplit('/', 1)[-1]] = href
    return out


def calendars_or_error():
    try:
        return {'names': list(calendars())}
    except Exception as e:  # no CalDAV account, server down
        return {'error': str(e) or repr(e)}


def calendar():
    """Path of the chosen calendar (setting: calendar), found once."""
    name = setting('calendar', '')  # '': the first calendar on the server
    if _calendar.get('name') != name:
        found = calendars()
        path = found.get(name) if name else next(iter(found.values()), None)
        if not path:
            raise RuntimeError('No calendar named %s on the server (Mail’s Settings)' % name)
        _calendar.update(name=name, path=path)
    return _calendar['path']


def find_event(uid):
    """Path of the calendar's event with this UID, else None."""
    q = ('<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><d:getetag/></d:prop>'
         '<c:filter><c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT"><c:prop-filter name="UID">'
         '<c:text-match collation="i;octet">%s</c:text-match></c:prop-filter></c:comp-filter></c:comp-filter>'
         '</c:filter></c:calendar-query>') % html.escape(uid)
    hrefs = [r.findtext('d:href', '', NS) for r in dav_xml('REPORT', calendar(), q, '1').findall('d:response', NS)]
    return next((h for h in hrefs if h.endswith('.ics')), None)


def calendar_state(msg):
    """{'in': on the calendar, 'answer': my answer there}; nothing to say without a CalDAV account."""
    text = calendar_text(msg)
    _, ev = event(text)
    try:
        href = find_event(ev['UID'][1].strip())
    except NoCalendar:
        return {'in': False, 'nocal': True}
    if not href:
        return {'in': False}
    status, data = dav('GET', href)
    if status != 200:
        return {'in': False}
    _, stored = event(data.decode('utf-8', 'replace'))
    return {'in': True, 'answer': me_in(stored, msg)[1] if stored else ''}


def answer_invite(msg, answer):
    """Accept or maybe: the event on the calendar with my answer. Decline: off the calendar.
    Returns (the reply mail for the organizer, whether the calendar changed)."""
    text = calendar_text(msg)
    _, ev = event(text)
    me, _ = me_in(ev, msg)
    reply = reply_mail(msg, text, answer)  # first: no calendar change for an answer that cannot be made
    if 'RECURRENCE-ID' in ev:  # one instance of a series: the stored event is the whole series
        return reply, False
    uid = ev['UID'][1].strip()
    try:
        href = find_event(uid)
    except NoCalendar:
        return reply, False
    if answer == 'DECLINED':
        if not href:
            return reply, False
        dav('DELETE', href)
    else:
        path = href or calendar() + re.sub(r'[^A-Za-z0-9@._-]', '_', uid) + '.ics'
        status, data = dav('PUT', path, with_answer(text, me, answer), {'Content-Type': 'text/calendar; charset=utf-8'})
        if status not in (200, 201, 204):
            raise RuntimeError('Calendar server refused the event (%d): %s' % (status, data[:200].decode('utf-8', 'replace')))
    return reply, True


def remove_event(msg):
    """Takes a cancelled event off the calendar; True when it was there."""
    _, ev = event(calendar_text(msg))
    if 'RECURRENCE-ID' in ev:  # one cancelled instance: keep the series
        return False
    href = find_event(ev['UID'][1].strip())
    if href:
        dav('DELETE', href)
    return bool(href)


# --- Falkon ---------------------------------------------------------------------------------

class Bridge(QObject):
    """window.external.extra.mail, in Falkon's isolated world only (web pages cannot reach it):
    call(op, json args) -> json result, {'error': ...} on failure."""

    def __init__(self):
        super().__init__()
        self.jobs, self.n = {}, 0
        self.notes = {}  # job -> whether an invitation's answer changed the calendar
        self.picked = set()  # files chosen in op_attach's dialog: the only ones a mail may carry
        self.timer = QTimer()
        self.timer.setSingleShot(True)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(lambda: QProcess.startDetached(SYNC, []))
        # Falkon's Python never lets other threads run on their own (it keeps the GIL): while worker
        # jobs run, this pump frees it a moment every 10 ms and runs their follow-up on the GUI thread
        self.pump = QTimer()
        self.pump.setInterval(10)
        self.pump.timeout.connect(lambda: self.tick())

        self.badge = lambda: None  # set by the plugin: redraw the toolbar buttons' unread count

    def changed(self):
        """Push local changes (moves, flags, sent mail) to the server soon, in one sync."""
        nm('new', '--quiet')
        self.timer.start()
        self.badge()

    @Slot(str, str, result=str)
    def call(self, op, args):
        try:
            a = json.loads(args or '{}')
            return json.dumps(getattr(self, 'op_' + op)(**a))
        except Exception as e:  # shown on the page
            return json.dumps({'error': str(e) or repr(e)})

    def op_folders(self):
        if not ROOT:  # the page shows its no-account line
            return {'folders': [], 'unread': 0, 'rev': '', 'noaccount': True}
        return {'folders': folders(), 'unread': int(nm('count', VIEWS[':unread'])), 'rev': nm('count', '--lastmod', '*').split()[-1]}

    def op_rev(self):
        if not ROOT:  # no account yet: look again, so mail-setup in a terminal shows up here
            load_account()
            if not ROOT:
                return {'rev': ''}
        return {'rev': nm('count', '--lastmod', '*').split()[-1]}

    def op_list(self, folder='', search='', offset=0):
        if not ROOT:
            return {'items': [], 'more': False}
        return listing(folder, search, offset)

    def op_logos(self, domains):
        """BIMI of these domains (DNS and the logo download in a thread): {domain: {logo, cert}}."""
        domains = [d for d in domains if re.fullmatch(r'[a-z0-9.-]{1,253}', d)][:50]
        def one(d):  # one failing lookup (DNS timeout, odd name) must not cost the others their logo
            try:
                return bimi(d)
            except Exception:
                return {'logo': False, 'cert': False}
        return {'job': self.later(lambda: {d: one(d) for d in domains})}

    def op_read(self, id, folder):
        out = read(id, folder)
        self.timer.start()  # the read flag goes to the server
        self.badge()
        return out

    def op_tag(self, id, tags):
        nm('tag', *tags, '--', 'id:' + quote(id))
        self.timer.start()
        self.badge()
        return {}

    def op_readall(self, folder):
        nm('tag', '-unread', '--', '%s and tag:unread' % scope(folder))
        self.timer.start()
        self.badge()
        return {}

    def op_move(self, id, folder, dest):
        move(id, folder, dest)
        self.changed()
        return {}

    def op_draft(self, kind='', id='', folder=''):
        return draft(kind, id, folder)

    def op_identities(self):
        return {'me': ME}

    def op_addresses(self):
        """Addresses I wrote to, most used first, for completion."""
        out = json.loads(nm('address', '--format=json', '--output=recipients', '--output=count',
                            '--deduplicate=address', 'from:' + quote(ME[0])))
        out.sort(key=lambda x: -x.get('count', 0))
        return {'addresses': [x.get('name-addr') or x.get('address') for x in out[:2000]]}

    def op_attach(self):
        paths, _ = QFileDialog.getOpenFileNames(QApplication.activeWindow(), 'Attach files', os.path.expanduser('~'))
        self.picked.update(paths)
        return {'files': [{'path': p, 'name': os.path.basename(p), 'size': os.path.getsize(p)} for p in paths]}

    def op_attachment(self, id, folder, n, save=False):
        p = attachments(parse(id, folder))[n]
        name = os.path.basename(p.get_filename() or '')
        if name in ('', '.', '..'):
            name = 'attachment'
        if save:
            path, _ = QFileDialog.getSaveFileName(QApplication.activeWindow(), 'Save attachment',
                                                  os.path.join(os.path.expanduser('~/Downloads'), name))
            if not path:
                return {}
        else:
            here = os.path.join(CACHE, hashlib.sha1(id.encode()).hexdigest()[:12])  # one folder per mail: no clash
            os.makedirs(here, exist_ok=True)
            path = os.path.join(here, name)
        with open(path, 'wb') as f:
            f.write(payload(p))
        if not save:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        return {}

    def op_send(self, mail):
        stale = [os.path.basename(p) for p in mail.get('files', []) if p not in self.picked]
        if stale:  # a draft from before a restart, or a script that is not the page
            raise RuntimeError('Attach again: ' + ', '.join(stale))
        if mail.get('fwd'):
            return {'job': self.submit(build(mail), mail['fwd']['id'], 'passed')}
        return {'job': self.submit(build(mail), mail.get('reply_to_id', ''))}

    def op_invite_state(self, id, folder):
        return {'job': self.later(lambda: calendar_state(parse(id, folder)))}

    def op_invite_answer(self, id, folder, answer):
        def then(result, job):
            reply, self.notes[job] = result
            self.submit(reply, id, job=job)
        return {'job': self.later(lambda: answer_invite(parse(id, folder), answer), then)}

    def op_invite_remove(self, id, folder):
        return {'job': self.later(lambda: {'changed': remove_event(parse(id, folder))})}

    def later(self, work, then=None):
        """Run work() (the calendar server) in a thread, so the window never waits on the network;
        the page polls op_job. then(result, job), when given, runs on the GUI thread (tick) when it is
        done, even if the page is closed by then."""
        self.n += 1
        job = self.n
        j = self.jobs[job] = {'state': 'sending', 'then': then, 'worker': True}

        def run():
            try:
                j.update(result=work(), state='done')  # result first: tick may look in between
            except Exception as e:
                j.update(state='error', error=str(e) or repr(e))

        threading.Thread(target=run, daemon=True).start()
        self.pump.start()
        return job

    def tick(self):
        time.sleep(0.001)  # the workers' moment with the GIL
        busy = False
        for job, j in list(self.jobs.items()):
            if j.get('worker') and j['state'] == 'sending':
                busy = True
            elif j.get('then') and j['state'] == 'done':
                then = j.pop('then')
                try:
                    then(j.pop('result'), job)  # e.g. the invitation's answer: submit() takes the job over
                except Exception as e:
                    self.jobs[job] = {'state': 'error', 'error': str(e) or repr(e)}
        if not busy:
            self.pump.stop()

    def submit(self, m, original='', mark='replied', job=None):
        """Send with msmtp in the background (the page polls op_job), then a copy to Sent and
        the original marked replied or passed (forwarded)."""
        data = m.as_bytes(policy=email.policy.SMTP)
        if job is None:
            self.n += 1
            job = self.n
        proc = QProcess()
        self.jobs[job] = {'state': 'sending', 'proc': proc}

        def fail(err):  # also a desktop notification: the tab may be closed by now
            self.jobs[job] = {'state': 'error', 'error': err, 'proc': proc}
            QProcess.startDetached('notify-send', ['-u', 'critical', '-a', 'Mail', '--',
                                                   'Mail not sent: ' + str(m['Subject'] or '(no subject)'), err])

        def done(code, status):
            if code or status != QProcess.ExitStatus.NormalExit:
                err = bytes(proc.readAllStandardError().data()).decode(errors='replace').strip()
                fail(err or 'msmtp failed (%d)' % code)
                return
            self.jobs[job] = {'state': 'sent', 'proc': proc}
            try:  # sent: what follows must not turn it into a failure (it would be sent twice)
                del m['Bcc']
                deliver(sent_folder(), m.as_bytes(policy=email.policy.SMTP))
                if original:
                    nm('tag', '+' + mark, '--', 'id:' + quote(original))
                self.changed()
            except Exception as e:
                print('mail: sent, but no copy in Sent: %s' % e)

        def failed(error):
            if error == QProcess.ProcessError.FailedToStart:  # no finished signal then
                fail('msmtp could not start (is it installed?)')

        proc.finished.connect(done)
        proc.errorOccurred.connect(failed)
        proc.start('msmtp', ['-t', '--read-envelope-from'])
        proc.write(data)
        proc.closeWriteChannel()
        return job

    def op_job(self, job):
        j = self.jobs.get(job, {'state': 'unknown'})
        if j.get('then'):  # its follow-up (tick) has not run yet
            return {'state': 'sending'}
        out = {k: v for k, v in j.items() if k not in ('proc', 'worker')}
        if job in self.notes:
            out['calendar'] = self.notes[job]
        return out

    def op_sync(self):
        """Sync now, and say how it went (stderr to a file: mail-sync's notifications keep pipes open)."""
        if not ROOT:
            raise RuntimeError('No mail account yet')
        self.n += 1
        job = self.n
        os.makedirs(CACHE, exist_ok=True)
        err = os.path.join(CACHE, 'sync.err')
        proc = QProcess()
        proc.setStandardOutputFile(QProcess.nullDevice())
        proc.setStandardErrorFile(err)
        self.jobs[job] = {'state': 'sending', 'proc': proc}

        def done(code, status):
            if code or status != QProcess.ExitStatus.NormalExit:
                text = read_file(err).decode(errors='replace').strip()
                self.jobs[job] = {'state': 'error', 'error': text or 'Sync failed (offline?)', 'proc': proc}
            else:
                self.jobs[job] = {'state': 'done', 'result': {}, 'proc': proc}

        def failed(error):
            if error == QProcess.ProcessError.FailedToStart:
                self.jobs[job] = {'state': 'error', 'error': 'mail-sync not found in ~/bin (stow script)', 'proc': proc}

        proc.finished.connect(done)
        proc.errorOccurred.connect(failed)
        proc.start(SYNC, [])
        return {'job': job}


def page_script():
    """The page's code (the inert <script id="code"> block of page.html), for the isolated world."""
    with open(PAGE, encoding='utf-8') as f:
        code = re.search(r'<script type="text/x-mail" id="code">(.*?)</script>', f.read(), re.S).group(1)
    script = QWebEngineScript()
    script.setName('falkon-mail')
    script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
    script.setRunsOnSubFrames(False)
    script.setSourceCode('(() => {%s})();' % code)
    return script


def icon_png(name, size):
    """A theme icon (the desktop's icon theme, as Falkon's own buttons) as PNG, at 2x for sharpness."""
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    QIcon.fromTheme(name, QIcon.fromTheme('folder')).pixmap(size * 2).save(buf, 'PNG')
    return buf.data().data()


def read_file(path):
    try:
        with open(path, 'rb') as f:
            return f.read()
    except OSError:
        return b''


def foreign(job):
    """A request made by a web site (not this extension's page, not the address bar)."""
    origin = job.initiator()
    return not origin.isEmpty() and origin.scheme() != 'extension'


class Handler(Falkon.ExtensionSchemeHandler):
    def __init__(self):
        super().__init__()
        self.icons = {}

    def requestStarted(self, job):
        url = job.requestUrl()
        if foreign(job):  # only the mail page itself and the address bar
            job.fail(QWebEngineUrlRequestJob.Error.RequestDenied)
        elif url.path() == '/logo':  # a BIMI logo from the cache: an SVG in <img> runs no script
            d = QUrlQuery(url).queryItemValue('d')
            path = os.path.join(CACHE, 'bimi', d + '.svg')
            if re.fullmatch(r'[a-z0-9.-]{1,253}', d) and os.path.exists(path):
                self.setReply(job, b'image/svg+xml', read_file(path))
            else:
                job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
        elif url.path() == '/icon':
            q = QUrlQuery(url)
            key = (q.queryItemValue('name'), int(q.queryItemValue('size') or 16))
            if key not in self.icons:
                self.icons[key] = icon_png(*key)
            self.setReply(job, b'image/png', self.icons[key])
        else:  # colours and Speed Dial's wallpaper (blurred by Noctalia) inline: the first paint is final
            wall = 'data:image/jpeg;base64,' + base64.b64encode(read_file(os.path.join(LOOK, 'wallpaper.jpg'))).decode()
            page = read_file(PAGE).decode().replace('<link rel="stylesheet" href="colors.css">',
                                                    '<style>%s</style>' % read_file(os.path.join(LOOK, 'colors.css')).decode())
            self.setReply(job, b'text/html', page.replace('url("wallpaper")', 'url("%s")' % wall).encode())


class MailButton(Falkon.AbstractButtonInterface):
    """Toolbar button: opens the mail tab, shows the inbox unread count."""

    def __init__(self, window):
        super().__init__()
        self.setIcon(QIcon.fromTheme('mail-message'))
        self.setTitle('Mail')
        self.setToolTip('Mail')
        self.clicked.connect(lambda controller: open_mail(window))

    def id(self):
        return 'mail-button'

    def name(self):
        return 'Mail'


def open_mail(window):
    """Switch to the window's mail tab, or open one."""
    tabs = window.tabWidget()
    for i in range(tabs.count()):
        if is_mail(tabs.webTab(i).url()):
            tabs.setCurrentIndex(i)
            return
    tabs.addView(QUrl('extension://mail/'), Falkon.Qz.NT_SelectedTab)


def is_mail(url):
    return url.scheme() == 'extension' and url.host() == 'mail'


class Mail(Falkon.PluginInterface, QtCore.QObject):
    def init(self, state, settingsPath):
        app = Falkon.MainApplication.instance()
        self.handler = Handler()
        app.networkManager().registerExtensionSchemeHandler('mail', self.handler)
        self.bridge = Bridge()
        Falkon.ExternalJsObject.registerExtraObject('mail', self.bridge)
        self.script = page_script()
        app.webProfile().scripts().insert(self.script)
        self.links, self.buttons = [], {}
        # lambdas, not bound methods: the plugin's QObject half is never set up
        self.conn(app.plugins().mainWindowCreated, lambda window: self.watch(window))
        self.conn(app.plugins().mainWindowDeleted, lambda window: self.forget(window))
        self.conn(QApplication.instance().aboutToQuit, lambda: self.unload())
        self.bridge.badge = lambda: self.badge()
        self.clock = QTimer()  # new mail comes from mail-sync, outside Falkon
        self.clock.setInterval(30000)
        self.conn(self.clock.timeout, lambda: self.badge())
        self.clock.start()
        for window in app.windows():
            self.watch(window)
        self.badge()

    def watch(self, window):
        tabs = window.tabWidget()
        self.conn(tabs.tabInserted, lambda i: self.new_tab(tabs, tabs.webTab(i)))
        self.buttons[window] = MailButton(window)
        window.navigationBar().addToolButton(self.buttons[window])

    def forget(self, window):
        button = self.buttons.pop(window, None)
        if button is not None:
            window.navigationBar().removeToolButton(button)

    def badge(self):
        try:
            n = unread()
        except RuntimeError:
            return
        for button in self.buttons.values():
            button.setBadgeText(str(n) if n else '')

    def new_tab(self, tabs, tab):
        """One mail tab per window: opening extension://mail/ again (a notification click, a
        mailto: link) switches to the open one and closes the new tab."""
        view = tab.webView()

        def loaded(url):
            self.links = [l for l in self.links if l[1] is not loaded]
            view.urlChanged.disconnect(loaded)
            if not is_mail(url):
                return
            for i in range(tabs.count()):
                other = tabs.webTab(i)
                if other is not tab and is_mail(other.url()):
                    tabs.setCurrentIndex(i)
                    if url.hasFragment():  # a mailto: link: the open page writes it
                        other.webView().load(url)
                    QTimer.singleShot(0, lambda: tab.closeTab())
                    return
        self.conn(view.urlChanged, loaded)

    def conn(self, signal, fn):
        """Connect, and remember it: all is cut at quit, before Python stops."""
        signal.connect(fn)
        self.links.append((signal, fn))

    def unload(self):
        if self.bridge is None:
            return
        for j in self.bridge.jobs.values():  # a mail still sending at quit: let it end, save it to Sent
            p = j.get('proc')
            if p is not None and p.state() != QProcess.ProcessState.NotRunning:
                p.waitForFinished(5000)
        if self.bridge.timer.isActive():
            QProcess.startDetached(SYNC, [])  # push the last changes now
        self.bridge.pump.stop()
        for signal, fn in self.links:
            try:
                signal.disconnect(fn)
            except (RuntimeError, TypeError):
                pass
        self.links = []
        self.clock.stop()
        app = Falkon.MainApplication.instance()
        for window in list(self.buttons):
            self.forget(window)
        app.webProfile().scripts().remove(self.script)
        Falkon.ExternalJsObject.unregisterExtraObject(self.bridge)
        app.networkManager().unregisterExtensionSchemeHandler(self.handler)
        self.bridge = None

    def showSettings(self, parent):
        """Settings, in notmuch's config ([mail]) where mail-sync reads them too. With no account
        yet, it asks for one first and hands it to mail-setup (password on stdin)."""
        load_account()  # mail-setup may have run in a terminal since
        d = QDialog(parent)
        d.finished.connect(d.deleteLater)  # freed once closed and read
        d.setWindowTitle('Mail')
        form = QFormLayout(d)
        new = not ROOT
        if new:
            name, addr, password, imap, smtp = (QLineEdit() for _ in range(5))
            password.setEchoMode(QLineEdit.Password)
            addr.setPlaceholderText('you@example.org')
            addr.textChanged.connect(lambda t: [h.setPlaceholderText('mail.' + t.partition('@')[2]) for h in (imap, smtp)])
            for label, field in (('Name:', name), ('Address:', addr), ('Password:', password),
                                 ('IMAP server (993):', imap), ('SMTP server (465):', smtp)):
                form.addRow(label, field)
        else:
            form.addRow('Account:', QLabel(ME[0] if ME else ROOT))
            aliases = QPlainTextEdit('\n'.join(ME[1:]))  # notmuch's user.other_email, the From list
            aliases.setPlaceholderText('One address per line')
            aliases.setFixedHeight(aliases.fontMetrics().lineSpacing() * 6)
            form.addRow('Aliases:', aliases)
            form.addRow('', QLabel('Replies to name+anything@ go out from that address.'))
        notify = QCheckBox('New mail in the inbox')
        notify.setChecked(setting('notify', 'true') != 'false')
        cal = QComboBox()  # the server's calendars, asked in the background; the data is the name saved
        chosen = setting('calendar', '')
        cal.addItem('First calendar', '')
        if chosen:
            cal.addItem(chosen, chosen)
            cal.setCurrentIndex(1)
        cal.setEnabled(False)
        calnote = QLabel()  # why the list stays as it is (no CalDAV account, server down)
        calnote.setEnabled(False)
        calnote.setWordWrap(True)
        calnote.hide()
        found = {}
        threading.Thread(target=lambda: found.update(calendars_or_error()), daemon=True).start()
        poll = QTimer(d)

        def fill():
            if not found:
                time.sleep(0.001)  # the thread's moment with the GIL (Falkon's Python keeps it)
                return
            poll.stop()
            if found.get('error'):
                calnote.setText(found['error'])
                calnote.show()
                return
            cal.clear()
            cal.addItem('First calendar', '')
            for n in found['names']:
                cal.addItem(n, n)
            if chosen and chosen not in found['names']:
                cal.addItem(chosen + ' (not on the server)', chosen)
            cal.setCurrentIndex(max(0, cal.findData(chosen)))
            cal.setEnabled(True)

        poll.timeout.connect(fill)
        poll.start(100)
        form.addRow('Notifications:', notify)
        form.addRow('Calendar for invitations:', cal)
        form.addRow('', calnote)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.rejected.connect(d.reject)
        setupnote = QLabel()  # mail-setup's error, the fields kept for another try
        setupnote.setWordWrap(True)
        setupnote.hide()
        form.addRow('', setupnote)
        form.addRow(buttons)
        ok = buttons.button(QDialogButtonBox.Ok)

        def setup():
            """mail-setup with the fields, password on stdin; the dialog closes only when it worked."""
            buttons.setEnabled(False)
            proc, wait = QProcess(), QEventLoop()  # the window keeps drawing while the keyring asks
            proc.finished.connect(wait.quit)
            proc.start(SETUP, [name.text().strip(), addr.text().strip(), imap.text().strip(), smtp.text().strip()])
            if not proc.waitForStarted():
                err = 'mail-setup not found in ~/bin (stow script)'
            else:
                proc.write(password.text().encode() + b'\n')
                proc.closeWriteChannel()
                wait.exec()
                if proc.state() != QProcess.ProcessState.NotRunning:  # Falkon is quitting
                    return
                err = '' if proc.exitStatus() == QProcess.ExitStatus.NormalExit and not proc.exitCode() else (
                    bytes(proc.readAllStandardError().data()).decode(errors='replace').strip() or 'mail-setup failed')
            buttons.setEnabled(True)
            if err:
                setupnote.setText(err)
                setupnote.show()
                return
            load_account()
            d.accept()

        if new:
            fields = lambda: bool(addr.text().strip() and password.text())
            for f in (addr, password):
                f.textChanged.connect(lambda _: ok.setEnabled(fields()))
            ok.setEnabled(False)
            buttons.accepted.connect(setup)
        else:
            buttons.accepted.connect(d.accept)
        accepted = d.exec() == QDialog.Accepted
        poll.stop()
        if accepted and ROOT:
            for key, value in (('notify', 'true' if notify.isChecked() else 'false'), ('calendar', cal.currentData() or '')):
                nm('config', 'set', 'mail.' + key, value)
            if not new:
                nm('config', 'set', 'user.other_email', *dict.fromkeys(  # one each, in order
                    a for a in aliases.toPlainText().split() if '@' in a and a.lower() != ME[0].lower()))
                load_account()

    def testPlugin(self):
        return True

    def populateWebViewMenu(self, menu, view, r):
        """On the mail page, Falkon's right-click menu is the mail app's: for the mail, folder,
        attachment or person under the mouse (links with a #kind=key fragment), else the page's.
        Links inside a mail, selected text and text fields keep Falkon's own menu."""
        if not is_mail(view.url()):
            return
        link = r.linkUrl()
        ours = is_mail(link) and '=' in link.fragment()
        if not ours and (not link.isEmpty() or view.hasSelection() or r.isContentEditable()
                         or not r.imageUrl().isEmpty() or not r.mediaUrl().isEmpty()):
            return
        kind, _, key = link.fragment(QUrl.ComponentFormattingOption.FullyDecoded).partition('=') if ours else ('', '', '')
        icon = QIcon.fromTheme
        run = lambda op: view.page().runJavaScript('mailpage.act(%s)' % json.dumps([kind, key, op]),
                                                    QWebEngineScript.ScriptWorldId.ApplicationWorld.value)
        add = lambda menu_, name, text, op: menu_.addAction(icon(name), text, lambda: run(op))
        menu.clear()
        if kind == 'm':
            tags = json.loads(nm('search', '--format=json', '--output=tags', 'id:' + quote(key)))
            here = files(key)
            folder = os.path.relpath(os.path.dirname(os.path.dirname(here[0])), ROOT) if here else ''
            add(menu, 'mail-message', 'Open', 'open')
            menu.addSeparator()
            add(menu, 'mail-reply-sender', 'Reply', 'reply')
            add(menu, 'mail-reply-all', 'Reply all', 'all')
            add(menu, 'mail-forward', 'Forward', 'forward')
            menu.addSeparator()
            if 'unread' in tags:
                add(menu, 'mail-mark-read', 'Mark as read', 'read')
            else:
                add(menu, 'mail-mark-unread', 'Mark as unread', 'unread')
            add(menu, 'mail-mark-important', 'Unflag' if 'flagged' in tags else 'Flag', 'flag')
            move = menu.addMenu(icon('folder'), 'Move to')
            for f in folders():
                if f['name'] != folder:
                    add(move, 'folder', f['name'], 'move:' + f['name'])
            if folder == 'Spam':
                add(menu, 'mail-folder-inbox', 'Not spam', 'notspam')
            else:
                add(menu, 'mail-mark-junk', 'Spam', 'spam')
            add(menu, 'edit-delete', 'Delete for good' if folder == 'Trash' else 'Delete', 'delete')
        elif kind == 'f':
            add(menu, 'folder-open', 'Open', 'open')
            add(menu, 'mail-mark-read', 'Mark all as read', 'readall')
            if not key.startswith(':'):  # not All mail, Unread
                menu.addSeparator()
                menu.addAction(icon('folder-new'), 'New subfolder…', lambda: self.folder_new(view, key + '/'))
                why = undeletable(key)
                gone = menu.addAction(icon('edit-delete'), 'Delete folder' + (' (%s)' % why if why else '…'),
                                      lambda: self.folder_delete(view, key))
                gone.setEnabled(not why)
        elif kind == 'a':
            add(menu, 'document-open', 'Open', 'open')
            add(menu, 'document-save-as', 'Save as…', 'save')
        elif kind == 'p':
            add(menu, 'mail-message-new', 'Write to %s' % key, 'write')
            menu.addAction(icon('edit-copy'), 'Copy address', lambda: QApplication.clipboard().setText(key))
        else:
            add(menu, 'mail-message-new', 'Write', 'compose')
            add(menu, 'view-refresh', 'Sync', 'sync')
            if ROOT:
                menu.addAction(icon('folder-new'), 'New folder…', lambda: self.folder_new(view, ''))

    def folder_new(self, view, parent):
        name, ok = QInputDialog.getText(view, 'New folder', 'Name (in %s):' % parent[:-1] if parent else 'Name:')
        name = name.strip()
        if not ok or not name:
            return
        try:
            if '/' in name:
                raise RuntimeError('No / in the name: make subfolders from a folder\'s menu')
            new_folder(parent + name)
        except (OSError, RuntimeError) as e:
            QMessageBox.warning(view, 'New folder', str(e))
            return
        self.bridge.timer.start()  # created on the server by the next sync
        self.refresh(view)

    def folder_delete(self, view, name):
        """Only an empty folder, asked first, and only once the server shows it empty too."""
        if QMessageBox.question(view, 'Delete folder', 'Delete the empty folder "%s", here and on the server?' % name,
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        proc, wait = QProcess(), QEventLoop()  # sync this folder first: mail that came to it on the server
        proc.finished.connect(wait.quit)
        proc.start('mbsync', ['mail:' + name])
        if proc.waitForStarted() and proc.state() != QProcess.ProcessState.NotRunning:
            wait.exec()
        if proc.state() != QProcess.ProcessState.NotRunning:  # Falkon is quitting
            return
        err = '' if proc.exitStatus() == QProcess.ExitStatus.NormalExit and proc.exitCode() == 0 else (
            bytes(proc.readAllStandardError().data()).decode(errors='replace').strip() or 'mbsync could not start')
        try:
            if err:
                raise RuntimeError('Could not check the server, nothing deleted:\n' + err)
            delete_folder(name)  # checks again: the sync may have brought mail
        except (OSError, RuntimeError) as e:
            QMessageBox.warning(view, 'Delete folder', str(e))
            self.refresh(view)
            return
        self.bridge.changed()  # the next sync deletes it on the server, then here
        self.refresh(view)

    def refresh(self, view):
        view.page().runJavaScript('mailpage.act(["", "", "folders"])', QWebEngineScript.ScriptWorldId.ApplicationWorld.value)


Falkon.registerPlugin(Mail())
