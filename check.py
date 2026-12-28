#!/usr/bin/env python3
"""Outside check (VictVest HQ job J3398, 29 Dec 2026).

Runs on GitHub's servers, not on victvest-hq, so it still speaks when that whole server is down.
Every 5 minutes (GitHub may start it a few minutes late) it opens:
  - https://ac.victvest.com/ and https://ac.victvest.com/cb/  -> must answer 200 with a page
  - https://loc.victvest.com                                 -> must answer 200 or 404 (an answer, not a timeout)
A failed check is tried again after 30 s. The first failed run posts ONE line in Server & Tech, then one reminder every
3 hours while it stays down, and one line when it works again. A clean run posts nothing. state.json (branch "state")
keeps the last result between runs.

A run that posts a down line, or cannot post at all, ends red, so GitHub also emails the account that owns the schedule.
Manual test: run the workflow by hand with test_url set to a dead address; it posts one TEST line and keeps no state.
Never prints the bot token or the chat id (they are repository secrets).
"""
import json, os, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

STATE = os.environ.get('STATE_FILE', 'state/state.json')
UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1'
TARGETS = (('https://ac.victvest.com/', (200,), '<html'),
           ('https://ac.victvest.com/cb/', (200,), '<html'),
           ('https://loc.victvest.com', (200, 404), ''))
REMIND = 3 * 3600
BEAT = 7 * 86400                                            # a commit at least weekly keeps GitHub from parking the schedule


def now(): return int(time.time())
def stamp(t): return datetime.fromtimestamp(t, timezone.utc).strftime('%d %b %H:%M UTC')


def fetch(url):
    """-> (status, body); status 0 = no answer (timeout, DNS, refused)."""
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    try:
        with urllib.request.urlopen(req, timeout=15) as r: return r.status, r.read(200000).decode('utf-8', 'replace')
    except urllib.error.HTTPError as e: return e.code, ''
    except Exception as e: return 0, type(e).__name__


def check(targets):
    bad = []
    for url, want, mark in targets:
        code, body = fetch(url)
        ok = code in want and (not mark or mark in body.lower())
        print(f'{url} -> {code or "no answer"}' + ('' if ok else f' (wants {"/".join(map(str, want))})'))
        if not ok: bad.append(f'{url} answers {code or "nothing (" + body + ")"}, wants {" or ".join(map(str, want))}')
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
            if j.get('ok'): print(f"posted in Server & Tech, message {j['result']['message_id']}"); return None
            err = str(j.get('description', 'no answer'))[:200]
        except urllib.error.HTTPError as e: err = f'HTTP {e.code}'
        except Exception as e: err = type(e).__name__
        time.sleep(5)
    return err


def main():
    test = (os.environ.get('TEST_URL') or '').strip()
    if test:                                                # manual test: the same check and post, no state
        bad = run(((test, (200,), ''),))
        if not bad: print('test URL answered 200, nothing posted'); return 0
        err = post('TEST of the outside check (GitHub, not on our server). Ignore.\n' + '\n'.join(f'- {b}' for b in bad))
        if err: print(f'post failed: {err}'); return 1
        return 0

    try: st = json.load(open(STATE))
    except Exception: st = {}
    bad, t, red, msg = run(TARGETS), now(), False, None
    if bad:
        if not st.get('down'):
            st.update(down=True, since=t, last_alert=t)
            msg = 'DOWN, seen from outside (GitHub, not on our server). If all three fail, the whole server may be down.\n'
        elif t - st.get('last_alert', 0) >= REMIND:
            st['last_alert'] = t
            msg = f"Still DOWN from outside since {stamp(st['since'])}.\n"
        if msg: msg += '\n'.join(f'- {b}' for b in bad) + '\nRUNBOOK: When a host fails.'; red = True
    elif st.get('down'):
        msg = f"Works again from outside (down since {stamp(st['since'])}, {(t - st['since']) // 60} min)."
        st.update(down=False, since=None, last_alert=None)
    st['bad'] = bad
    if t - st.get('beat', 0) >= BEAT: st['beat'] = t
    if msg:
        err = post(msg)
        if err:
            print(f'post failed: {err}'); red = True
            if st.get('down'): st['last_alert'] = 0         # try the post again on the next run
    os.makedirs(os.path.dirname(STATE) or '.', exist_ok=True)
    with open(STATE, 'w') as f: json.dump(st, f, indent=1, sort_keys=True); f.write('\n')
    return 1 if red else 0


if __name__ == '__main__':
    sys.exit(main())
