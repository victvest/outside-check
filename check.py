#!/usr/bin/env python3
"""Outside check: runs on GitHub's servers, not on ours, so it still speaks when our whole server is down.

Every 5 minutes (GitHub may start it a few minutes late) it opens:
  - https://ac.victvest.com/ and https://ac.victvest.com/cb/  -> must answer 200 with a page
  - https://loc.victvest.com                                 -> must answer 200 or 404 (an answer, not a timeout)
A failed check is tried again after 30 s. The first failed run posts ONE line in the team chat, again when the set of failing
addresses changes, one reminder every 3 hours while it stays down, and one line when all answer again. A clean run posts nothing.
state.json (branch "state") keeps the last result between runs.

A run that posts a down line, or cannot post at all, ends red, so GitHub also emails the account that owns the schedule.
Manual test: run the workflow by hand with test_url set to a dead address; it posts one TEST line and keeps no state.
Never prints the bot token or the chat id (they are repository secrets).
"""
import json, os, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

STATE = os.environ.get('STATE_FILE', 'state/state.json')
UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1'
TARGETS = (('https://ac.victvest.com/', (200,), '<html'),
           ('https://ac.victvest.com/cb/', (200,), '<html'),
           ('https://loc.victvest.com', (200, 404), ''))
REMIND = 3 * 3600
BEAT = 7 * 86400                                            # a commit at least weekly on the state branch
DUBAI = timezone(timedelta(hours=4))


def now(): return int(time.time())
def stamp(t): return datetime.fromtimestamp(t, DUBAI).strftime('%d %b %H:%M') + ' Dubai'


def fetch(url):
    """-> (status, why); status 0 = no answer."""
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    try:
        with urllib.request.urlopen(req, timeout=15) as r: return r.status, r.read(200000).decode('utf-8', 'replace')
    except urllib.error.HTTPError as e: return e.code, ''
    except Exception as e:
        timed = isinstance(e, TimeoutError) or isinstance(getattr(e, 'reason', None), TimeoutError)
        return 0, 'timed out' if timed else 'could not connect'


def check(targets):
    bad = []
    for url, want, mark in targets:
        code, body = fetch(url)
        if code == 0: why = f'no answer ({body})'
        elif code not in want: why = f'answers {code}, wants {" or ".join(map(str, want))}'
        elif mark and mark not in body.lower(): why = f'answers {code} but shows no page'
        else: why = None
        print(f'{url} -> ' + (why if code == 0 else f'{code}' + (f' ({why})' if why else '')))
        if why: bad.append((url, why))
    return bad


def run(targets):
    bad = check(targets)
    if bad:                                                 # one blip is not an outage
        time.sleep(30); bad = check(targets)
    return bad


def post(text):
    tok, chat, thread = os.environ.get('TG_BOT_TOKEN'), os.environ.get('TG_CHAT_ID'), os.environ.get('TG_THREAD_ID')
    if not tok or not chat: return 'bot secrets missing'
    data = {'chat_id': chat, 'text': text[:4000], 'link_preview_options': json.dumps({'is_disabled': True})}
    if thread: data['message_thread_id'] = thread
    req = urllib.request.Request(f'https://api.telegram.org/bot{tok}/sendMessage', data=urllib.parse.urlencode(data).encode())
    for _ in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r: j = json.loads(r.read() or b'{}')
            if j.get('ok'): print(f"posted, message {j['result']['message_id']}"); return None
            err = str(j.get('description', 'no answer'))[:200]
        except urllib.error.HTTPError as e: err = f'HTTP {e.code}'
        except Exception as e: err = type(e).__name__
        time.sleep(5)
    return err


def lines(bad): return '\n'.join(f'- {u} {why}' for u, why in bad)


def main():
    test = (os.environ.get('TEST_URL') or '').strip()
    print(f"posts go to topic {os.environ.get('TG_THREAD_ID') or 'none (General)'}")
    if test:                                                # manual test: the same check and post, no state
        bad = run(((test, (200,), ''),))
        if not bad: print('test URL answered 200, nothing posted'); return 0
        err = post('TEST of the outside check (GitHub). Ignore.\n' + lines(bad))
        if err: print(f'post failed: {err}'); return 1
        return 0

    try: st = json.load(open(STATE))
    except Exception: st = {}
    bad, t, red, msg, up = run(TARGETS), now(), False, None, False
    urls = sorted(u for u, _ in bad)
    if bad:
        if len(bad) == len(TARGETS):
            head = 'SERVER DOWN? All 3 addresses fail from outside (GitHub). First: reboot the server in the host panel.'
        else:
            head = f'PART DOWN from outside (GitHub): {len(bad)} of 3 fail, the server still answers.'
        if not st.get('down'):
            st.update(down=True, since=t, last_alert=t); msg = head
        elif urls != st.get('urls'):
            st['last_alert'] = t; msg = f"Changed: {head} Down since {stamp(st['since'])}."
        elif t - st.get('last_alert', 0) >= REMIND:
            st['last_alert'] = t; msg = f"Still: {head} Down since {stamp(st['since'])}."
        if msg: msg += '\n' + lines(bad) + '\nRUNBOOK: When a host fails, Outside check.'; red = True
        st['urls'] = urls
    elif st.get('down'):
        up = True
        msg = f"All 3 answer again from outside (down {(t - st['since']) // 60} min, since {stamp(st['since'])})."
    if t - st.get('beat', 0) >= BEAT: st['beat'] = t
    if msg:
        err = post(msg)
        if err:
            print(f'post failed: {err}'); red = True
            if st.get('down'): st['last_alert'] = 0         # try the post again on the next run
        elif up: st.update(down=False, since=None, last_alert=None, urls=[])
    os.makedirs(os.path.dirname(STATE) or '.', exist_ok=True)
    with open(STATE, 'w') as f: json.dump(st, f, indent=1, sort_keys=True); f.write('\n')
    return 1 if red else 0


if __name__ == '__main__':
    sys.exit(main())
