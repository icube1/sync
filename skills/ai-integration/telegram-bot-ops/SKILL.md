---
name: telegram-bot-ops
description: "Operate Hermes and VPS Telegram bots (health tracker)."
version: 1.0.0
author: Hermes Agent + User
license: MIT
platforms: [windows, linux]
metadata:
  hermes:
    tags: [telegram, bots, health-tracker, vps, systemd, troubleshooting]
    related_skills: [hermes-agent, health-tracker, local-ai-infra]
---

# Telegram Bot Ops (Hermes + @openclawgateway_bot)

Use when the user reports a Telegram bot misbehaving, wants to change the health
tracker flow, check logs, restart a bot, or asks what bots they run.

## When to Use

- The user says a Telegram bot is silent, ignores a number/answer, or stuck on a step
- Need bot status, logs, restart, or a code change deployed to `/opt/trackers/bot.py`
- Question about which bots exist, their tokens, tokens' owners, or scheduling
- Editing health-tracker flows (morning, weight, measurements, workouts, calories)

## Fleet

Two bots, do not confuse them:

1. **Hermes** — in-process native adapter. Token/allowlist/proxy in
   `$HERMES_HOME/.env` (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USERS`,
   `TELEGRAM_PROXY=socks5h://127.0.0.1:1081`). Handles chats with the user directly.
2. **@openclawgateway_bot** (display name "Chatty", id `9274197029`) — health
   tracker bot on the Indian VPS. **Fully managed by Hermes through SSH**; the
   OpenClaw naming is historical, do not reintroduce OpenClaw here.

## VPS access

```bash
ssh -i ~/.ssh/vps_india -o BatchMode=yes -o ConnectTimeout=10 root@5.253.30.126
```

- Key is `~/.ssh/vps_india`; it is **not** aliased in `~/.ssh/config` (the only
  alias there, `2.56.172.94`, is a different machine). Only `root` accepts this key.
- Host is `vm15976165.example.com`, timezone `Asia/Yekaterinburg` for the bot
  (`Environment=TZ=Asia/Yekaterinburg` in the unit), IST for the OS.
- The same box also runs `shadowsocks`, `amnezia-*` docker containers and Xray on
  443/8443 — never touch those when working on the bot.

## Health tracker (`/opt/trackers`)

```
/opt/trackers/
├── bot.py            # whole bot: ~550 lines, no deps beyond stdlib
├── bot.token         # 0600, owner trackers — NEVER print or copy it out
├── server.py         # local web UI / API
├── data/             # days.json, workouts.json, measures.json
├── state/bot_state.json   # sessions, getUpdates offset, last_* markers
├── backups/          # bot.py.bak-<timestamp> before every edit
└── trackers/         # front-end of the tracker
```

Service: `bot.service` (`systemctl status|restart bot.service`), user `trackers`,
`Restart=always`. Schedule inside `bot.py`: morning card 08:00 (alcohol + sleep),
weigh-in Monday 11:00, measurements every 13 days at 11:30, one reminder 13:00.
Flows: `morning`, `day` (weight), `measure` (chest, waist, hips, arms, legs),
`training`. Manual triggers: `/test`, `/testday`, `/testmeasure`, `/kcal`, plus
keywords «утро», «вес», «замер», «тренировка», «калории».

## Food mode (DeepSeek vision -> KBJU)

Added 2026-11-23. `bot.py` now has a «Еда» button / `/food` that puts
`state["food_mode"]=True`; then any photo (or `/стоп` to exit) is scored for
calories/macros and written to `data/health/food.json`.

- Key: `/opt/trackers/deepseek.key` (0600, owner `trackers`). Never inline it.
- Request: `POST https://api.deepseek.com/chat/completions`, model `deepseek-flash`,
  `thinking: {type: disabled}` (otherwise tokens burn on `reasoning_content` and
  `content` comes back empty), `response_format: {type: json_object}`,
  `temperature: 0`, `max_tokens: 500`.
- Image: Telegram `getFile` → `https://api.telegram.org/file/bot<token>/<path>` →
  base64 data URL with `detail: low` (~290 prompt tokens per photo, ~1-2 s).
- Prompt lives in `FOOD_SYS`: returns `{"items": [{"name","kcal","p","f","c"}], "note"}` —
  one element per dish, macros for the whole portion, not per 100 g. `food_items()`
  also accepts the legacy single-object answer. `food_save()` writes one row per item
  and replies with a bullet list + «В этом приёме» + «За день» when there are 2+ items.
- **Photo captions are used.** `food_from_photo()` passes the caption as the user
  text, so «порция 300 г, плюс хлеб 50 г» improves accuracy a lot — recommend it.
- Parse the answer defensively: try `json.loads` first, then
  `json.JSONDecoder().raw_decode(txt[txt.find("{"):])`. Greedy `\{.*\}` regex
  explodes with `Extra data` when the model emits two objects.
- **«Еда» shows the running scoreboard**, not just a hint: `food_summary()` =
  today's kcal/macros + today's target (`base + burned_today`) + weekly average over
  days that have records + week target `7×base + burned_week` + how much is left per
  remaining day. `base = Mifflin BMR × ACTIVITY[activity] × 0.85` (personal_data.json,
  weight from `last_weight()`); workouts come from `workouts.json` via `workout_burn()`
  (MET 5 lifting, 3.5 walk). Keep that formula in sync with `calories_report()`.
- **Albums (media groups).** Telegram delivers a photo album as several messages with
  one `media_group_id`. `on_message` buffers them in `state["albums"]`; `flush_albums()`
  runs in the main loop after each batch once the group has been quiet for `ALBUM_WAIT`
  (2.5 s) and sends **one** request with up to `ALBUM_MAX` (6) images, so the user gets
  one combined answer instead of N replies. Raise the count, not the wait, if needed.
- **Keyboard only refreshes when the bot sends `reply_markup`.** After changing
  `REPLY_KB`, push it once: `send_menu(chat_id, "...")`, or the user keeps the old
  buttons while `/`-commands (setMyCommands) already show the new ones.
- Reply format (kept one line + daily total):
  `<name> ~520 ккал · Б38 Ж24 У36` / `За день: 1840 ккал · …`.
- Data rows: `{date, ts, src: photo|text, name, kcal, p, f, c, note}`; `/foodreport`
  («что съел») prints today's list.

## Runbook

Check health:

```bash
ssh -i ~/.ssh/vps_india root@5.253.30.126 'systemctl is-active bot.service; journalctl -u bot.service -n 30 --no-pager'
```

What the user is stuck on (session state, not messages):

```bash
ssh -i ~/.ssh/vps_india root@5.253.30.126 'python3 -m json.tool /opt/trackers/state/bot_state.json'
```

Deploy a change (always in this order):

1. Edit locally, `scp -i ~/.ssh/vps_india <file> root@5.253.30.126:/tmp/<file>`.
2. Patch script backs up `/opt/trackers/bot.py` to `backups/bot.py.bak-<ts>`.
3. `python3 -m py_compile /opt/trackers/bot.py` — must print nothing.
4. `systemctl restart bot.service`, then `journalctl -u bot.service -n 5` for
   `bot started, chat_id=...`.
5. Verify state file survived (`sessions` untouched).

Test parsing without spamming the user (bot.py is `__main__`-guarded, so it imports):

```python
import importlib.util, shutil, sys
sys.path.insert(0, "/opt/trackers")
spec = importlib.util.spec_from_file_location("botmod", "/opt/trackers/bot.py")
bot = importlib.util.module_from_spec(spec); spec.loader.exec_module(bot)
shutil.copy2("/opt/trackers/state/bot_state.json", "/tmp/test_state.json")
bot.STATE = "/tmp/test_state.json"          # keep the real state read-only
bot.api = lambda m, **p: {"ok": True, "result": {"message_id": 999}}  # or capture calls
bot.on_message(state, {"message_id": 1, "chat": {"id": state["chat_id"]}, "text": "95 см"})
```

Run it as `sudo -u trackers python3 /tmp/test.py` from `/opt/trackers`.

## Alcohol flow (current)

Morning flow is two steps: `alcohol_type` (Ничего / Пиво / Вино / Крепкое, callbacks
`at:*`) then `alcohol_qty` with per-type buttons (`aq:<type>:<qty>:<unit>`) plus a
free-text fallback («3 бутылки», «0,75 бутылки», «200 мл», «3» = 3×50 мл for spirits).
Grams: beer 20/0.5 л bottle; wine 15/150 мл glass or 74/0,75 л bottle; spirits ml×0.32.
Saved to the day row as `alcohol` (label), `alcohol_type`, `alcohol_qty`,
`alcohol_unit`, `alcohol_g`. Free-text input is gated: it only parses after the user
taps «Больше» (sets `alcohol_custom`); otherwise text gets «выбери кнопкой».

Limits are **weekly only**: `ALCOHOL_WEEK_LIMIT = 100` g, Monday–Sunday. The morning
flow answers, then `finish()` sends `remainder_text()` — the grams left this week with
beer/wine/spirit equivalents («Неделя закрыта…» when exhausted). There is no per-evening
limit in messages, but `ALCOHOL_LIMIT = 60` still drives the legacy constant only.
`weekly_summary_text()` runs Sunday `WEEKLY_AT` 20:00 with a Monday 09:00–12:00
catch-up (state key `last_weekly`), and is also on demand via `/week`/«сводка».
`LEGACY_GRAMS` maps old category rows (`strong`, `wine_bottle`, …) to grams so old
days still count. «Ничего» pops the qty step before advancing. The legacy
`alcohol` step and its `a:*` callbacks stay in `STEPS`/`LABELS` so old sessions and
old rows still render.

## Лайт-фиксы (применены 2026-11-24, bot.py ~1690 строк)

- **Даты.** `target = вчера` только у `morning`; `start_manual`/`start_at` для day/measure/training ставят сегодня. Тренировка пишется `session["date"]`, иначе выпадает из `burned_today`.
- **Алкоголь пишется сразу.** `save_morning_alcohol(session)` вызывается в `at`, `aq` и текстовом вводе количества: ack «Записал: …» больше не врёт, если флоу не дошёл до сна.
- **Единицы.** `alcohol_grams`: beer `мл` = `20*qty/500`; spirits `бутылка`→×500 мл, `шот/рюмка/бокал`→×50 мл. Иначе «500 мл» пива давало 10 000 г, а «полбутылки» крепкого — 0.16 г.
- **Режим еды.** Для food_mode отдельный узкий `food_control` (только команды и меню-слова) — числовой ответ на карточку веса/замера больше не уходит в DeepSeek. «меню» и `start_manual` сбрасывают `food_mode`; `food_day` в state гасит режим на новых сутках.
- **Голое число больше не вес.** Без карточки — только `вес 91` / «Вес»; иначе подсказка.
- **Отмена и undo.** «отмена»/`/cancel` закрывает все сессии; `/undo`/«убери» удаляет последнюю запись еды.
- **Ошибки DeepSeek.** `ds_json` возвращает `{"__error": "…"}` на 402/429/timeout, `food_save` его показывает вместо «Не разобрал».
- **Мелочи.** `last_measure` ставится и при полном пропуске замеров; недельная сводка ставит `last_weekly` только при успешном `send`; 409 → `SystemExit(1)`; напоминание только на первом шаге; сессии сбрасываются после 04:00, а не в полночь; старая inline-клавиатура гасится `editMessageReplyMarkup`; `personal[-1]` и пол в BMR; БЖУ с «г»; `/morning`, `/weigh`, `/measure`, `/undo` в меню команд.

## Второй этап (тоже применён 2026-11-24)

- **Подтверждение и удаление еды.** У каждой записи есть `file` (file_id фото) и общий `ts` на приём; повторное фото того же блюда даёт «Это фото уже записано» вместо дубля, под ответом висит кнопка «🗑 Убрать» (`fe:del:<ts>`), плюс `/undo`.
- **«← Назад». ** `card_kb` добавляет кнопку при `idx > 0`, callback `bk:1` откатывает шаг без потери ответов.
- **Тренировка «Другое».** Кнопка `d:custom` ставит `await_minutes` и ждёт число 5–300 в тексте.
- **Сон числом.** В `daily_log` пишутся и `sleep` (категория), и `sleep_hours` (5/7/9); `sleep_hours(row)` понимает и число с ПК-трекера.
- **Недельная цель.** Считается по прошедшим дням (`base × passed`), а не `7×base` — иначе в понедельник «остаток на неделю» врал.
- **Режим еды: «остаток»** показывает калории (`food_summary`), а не граммы алкоголя.
- **Сервер трекеров.** `merge` в `server.py` теперь целиком под `threading.RLock()` — два одновременных POST больше не теряют записи.

## Когда провайдер банит IP VPS (случилось 2026-12-14)

Симптом: Hermes-бот в Telegram молчит, `gateway_state.json` → `telegram.state:
retrying`, `error_code: telegram_connect_error`, в логе `httpx.ConnectError: All
connection attempts failed`, `Reconnect telegram failed, next retry in 300s`.

Диагностика по шагам (не путать бан IP с падением сервера):

1. `curl --socks5-hostname 127.0.0.1:1081 https://api.telegram.org/` — если 000,
   прокси-путь мёртв.
2. Проверить VPS снаружи: `curl -s -H 'Accept: application/json'
   'https://check-host.net/check-tcp?host=<ip>:22&max_nodes=5'`, затем
   `check-result/<request_id>`. Живые ноды за 0.1 с = сервер в порядке, а
   трасса с PC умирает на 3-м хопе → блокирует провайдер, не хостинг.
3. Проверить, какие IP api.telegram.org живы: `curl -s
   --resolve api.telegram.org:443:<ip> https://api.telegram.org/bot$TOK/getMe`.
   У этого провайдера `149.154.167.220` отвечает, `149.154.166.110` (его отдаёт
   системный DNS) и AAAA — заблокированы.

Фикс без перезапуска шлюза (важно: restart шлюза убивает текущий ход агента):
`C:/Users/USER/sslocal/tg_socks.py` — маленький SOCKS5 на `127.0.0.1:1081`,
который переписывает CONNECT к `api.telegram.org` на живой край. `TELEGRAM_PROXY`
в `.env` уже указывает на 1081, адаптер сам переподключается на очередном ретрае
(до 5 минут) — рестарт не нужен. Автозапуск: `Startup/tg-socks-1081.vbs` →
`tg_socks_loop.bat` (перезапуск при падении). Старый `ssh -D 1081` туннель на
забаненный VPS отключён переименованием в `ssh-tunnel-1081.vbs.off`.

Нативная альтернатива: убрать `TELEGRAM_PROXY` из `.env` — тогда адаптер сам
ходит по fallback-IP (`SEED_FALLBACK_IPS` = 149.154.166.110, 149.154.167.220),
но fallback включается ТОЛЬКО без прокси и требует рестарта шлюза.

## Pitfalls (learned the hard way)

- **Patched `STATE`/`DATA` in a test is not enough.** `upsert_day()` and the other
  helpers close over the module-level `DAILY` constant, so a mock test writes into
  the real `data/health/daily_log.json`. When testing, patch `bot.DAILY`,
  `bot.WORKOUTS`, `bot.STATE` **and** run against a copy, then diff the real file.
  Test files must live in `/opt/trackers/tmp` owned by `trackers` — `/tmp` writes
  fail for that user and root-in-`/tmp` hits permission oddities.

- **Silent drops were the top complaint.** `on_message` used to accept only a bare
  number matching `^(?:вес[ау]?|вешу)?\s*\d{1,3}([.,]\d)?$` and `return`ed without
  any reply, so «95 см», «талия 94,5» or any typo looked like the bot hung on the
  step. Fix (already applied): if a session sits on a `weight`/`number` step, take
  the first number out of any text, and if there is none reply «Не понял. Пришли
  числом…» instead of silence.
- **`food_mode` must not swallow menu words.** After moving food-text handling to the top
  of `on_message`, «Еда», «Калории», «Что съел», «Остаток», «Сводка» went to the model as
  food descriptions → «Не разобрал, что это» on every button. Keep `MENU_WORDS` /
  `MENU_PARTS` (module-level) and treat them as control input before food text.
- **Quick alcohol logging.** «Алкоголь» / `/alc` sends a card with `ac:wine|beer|spirit|close`
  buttons; `add_alcohol()` writes grams into *today's* `daily_log` row (`alcohol_g`
  accumulates: 18.5 / 20.0 / 15.78 g per unit) and the card re-renders with grams and
  kcal (7 kcal/g). Morning card still logs yesterday.
- **Каждый шаг должен давать новое сообщение, а не тихий `editMessageText`.** Жалоба «бот не пишет, сколько я отметил»: кнопки меняли текст карточки на месте, без пузыря и уведомления, и шаг выглядел как зависание. Правило: в `on_callback` все переходы — `advance(..., fresh=True)`, а на шаге `aq` сначала `send(chat_id, "Записал: %s" % alcohol_label(...))`. Итог `finish()` — «Записано за ДД.ММ: …» (дата в подписи, не ISO).
- **Нажатия кнопок не логировались вообще.** `on_callback` писал в journalctl только `ac:*`, поэтому «не отвечает» нельзя было отличить от «не нажал». Теперь первая строка — `log("cb", chat_id, msg_id, data)`.
- **«✅ Всё верно» на первом шаге закрывал опрос без сна.** Жалоба «не пришло сообщение про продолжительность сна»: `ok:all` обнулял сессию сразу, сон не спрашивался, а «➕ Дополнить → 😴 Сон» вызывал `start_manual(morning)` и снова спрашивал алкоголь. Фикс: `ok:all` прыгает на шаг `sleep`, если он не отвечен (`sess["idx"] = sess["steps"].index("sleep")`), а `al:sleep` открывает карточку через `start_at(state, chat_id, "morning", "sleep")` — сессия из одного шага, target = вчера.
- **Morning card escape hatches.** The first step carries `ok:all` («✅ Всё верно» — clears
  the session and sets `last_ping`) and `add:all` («➕ Дополнить» — shows `ADD_KB`:
  alcohol/sleep/weight/measure/training, each starting its flow via `al:<flow>`).
- **Test harnesses must override `STATE` *and* `FOOD`/`DAILY`.** A routing test that only
  redirected `STATE` wrote a fake «майонез 300 ккал» into the live `food.json` and made
  the user's day total wrong. Always point every data path at `/tmp/...` before feeding
  messages into `on_message`.
- **Labels are confirmed, never trusted blindly.** `label_read()` asks for
  `{mode:"label", per, kcal, p, f, c}`, validates `4P+9F+4C` against kcal, retries
  rotated copies (Pillow, 90/270/180, `detail:high`) when digits don't add up, and
  `food_save()` parks the result in `state["pending_food"]` asking «Записать? да/нет».
  A model that misreads a label still returns self-consistent numbers, so validation
  alone is not enough — the confirmation step is what protects the data.
- **Keyword branches are substring matches — they hijack free text.** `elif "утро" in low`
  fired on «я утром съел…», starting a morning card instead of logging food. Rule:
  handle `food_mode` text **before** the keyword chain (only `/…`, «стоп», «меню»
  escape it), and match short keywords with `low in (...)` rather than `in low`.
- **In-place `editMessageText` looks like silence.** Editing the original card gives
  no notification and no new bubble, so a step that advanced is invisible if the
  card is scrolled away — this was the second half of the «бот не отвечает» reports.
  Rule: answers typed as text must produce **new messages** (ack «Записал: талия 97 см»
  + next card). `advance(..., fresh=True)` does that; `finish()` also sends a new
  message instead of editing. Edit-in-place is now only for inline-button taps.
- **Resume a stuck session.** After any deploy, push the pending card with
  `send_card(state, session, chat_id)` from a `__main__`-guarded import (see the
  resume pattern) so the user is not left waiting on a dead card.
- **`editMessageText` failure must not strand the flow.** `advance()` now falls back
  to sending a fresh card when the edit fails; without it the user sees nothing and
  the session looks frozen.
- **Log incoming text.** `on_message` logs `msg <id> <text[:120]>`; journalctl is
  the only place to see what the user actually sent.
- **`403 Forbidden: bot was blocked by the user`** means the user blocked the bot,
  not a code bug — ask them to unblock and press /start.
- **One token = one poller.** Two `getUpdates` consumers on the same token give
  `409 Conflict` and random silence. Note: `~/.openclaw/openclaw.json` on the PC
  currently holds the **same token as Hermes** (`botToken` == `TELEGRAM_BOT_TOKEN`),
  so a running local OpenClaw gateway fights Hermes for updates — keep it off.
- **Network noise is normal on this VPS**: `URLError(101 Network is unreachable)`,
  `429 Too Many Requests`, `502 Bad Gateway`, TLS handshake timeouts. The loop
  retries every 5 s; only worry if no `morning card sent` / no `saved` entries for
  a whole day.
- **Measurements land in `data/days.json`** via `upsert_day(date, {...})`, keys
  `chest/waist/hips/arms/legs` (also `weight`, `alcohol`, `sleep`). The bot keeps
  `last_measure` in state to schedule the next one every 13 days.
- **Timezone.** Always judge «missing 08:00 card» in `Asia/Yekaterinburg`, not IST.
