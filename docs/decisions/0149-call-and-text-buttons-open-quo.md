---
id: 149
title: "Call and text buttons open Quo on Android"
summary: "On Android, call and text buttons are intent links naming Quo: a dial intent for calls, Quo's message link for texts, and an https fallback page, since Chrome drops tel: and sms: fallbacks."
date: 2026-12-02
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-02
supersedes: []
superseded_by: []
related: [app/control/phone_links.py, app/control/templatetags/control.py, app/control/templates/control/_contact.html, app/control/templates/control/phone.html, app/control/static/control/app.js, docs/reference/control-app.md, docs/reference/configuration.md, data/configuration.yaml, docs/guides/installing-the-control-app.md, docs/decisions/0133-texting-through-quo.md]
---

# 0149: Call and text buttons open Quo on Android

**Status:** accepted · **Date:** 2026-12-02 · **Area:** control-app

## Context

The control app's call and text buttons were plain `tel:` and `sms:` links. They appear on call to confirm, the customer and job screens, "needs you" and the request screens. On the Pixel each tap asked which app to use. Calls and texts to customers should go through Quo, from the business number. The owner wants that without making Quo the phone's default for calls or texts, which would change every other app too.

What was checked on 2026-12-02:

- **Quo's Android package** is `com.openphone`.
- **Calls.** Quo can be chosen as a phone's calling app. Android allows that only for an app that takes the dial action on `tel:`. Quo's help says that choice is limited on Android 13 and newer, and its app manifest couldn't be read, so its handling of dial on the Pixel isn't confirmed.
- **Texts.** Quo documents nothing about `sms:` on Android, and it isn't a carrier texting app. It does document its own links for other apps to open it: `openphone://dial?number=…` and `openphone://message?number=…&from=…&text=…`. The Quo app opens with the dialer or the message composer filled in.
- **Fallbacks.** Chrome on Android follows an intent link's `S.browser_fallback_url` when the app isn't installed, but only an http or https one. Chromium's `ExternalNavigationHandler` discards any other scheme, so a `tel:` or `sms:` fallback would do nothing. The link would likely open the Play Store instead.

## Decision

On Android (by the browser's User-Agent), every call and text button is an Android intent link that names Quo's package. The package is the setting `QUO_ANDROID_PACKAGE`, `com.openphone` by default.

- **A call** is the dial intent on the number:
  `intent:+14235550142#Intent;scheme=tel;action=android.intent.action.DIAL;package=com.openphone;S.browser_fallback_url=…;end`
- **A text** uses Quo's own conversation link, with the business number (`QUO_FROM_NUMBER`) as `from` and any message filled in:
  `intent://message?number=%2B14235550142&from=4235550100&text=…#Intent;scheme=openphone;package=com.openphone;S.browser_fallback_url=…;end`
- **The fallback**, for a phone without Quo, is the control app's `/phone/` page. The plain `tel:` or `sms:` link goes after its "#", which the browser never sends to the server, so no number or message reaches a log. The page opens only a link of exactly that form, and shows it as a button in case the browser wants a tap.
- **Off Android** (a computer, an iPhone), the buttons stay plain `tel:` and `sms:` links.

Every part of a link is URL-encoded, so a message can't end the intent early or name another app. Push notifications carry no call or text buttons, so they are unchanged; tapping "Call to confirm" opens the job, whose buttons open Quo.

## Alternatives considered

- **An `sms:` send intent naming Quo for texts.** Quo documents no handling of `sms:`. If it doesn't take it, Chrome would use the fallback every time and Quo would never open for a text.
- **`tel:` and `sms:` as the fallback.** Chrome discards them, as above.
- **Quo's `openphone://dial` link for calls too.** It is documented, where the dial action on Android 13 and newer isn't confirmed. The dial intent was asked for and is the standard one. If the Pixel shows that Quo doesn't take it, calls can switch to `openphone://dial` in `phone_links.call_url` alone.
- **Making Quo the phone's default calling app.** That changes every other app's calls. Quo's help also says the option is limited on Android 13 and newer.

## Consequences

- On the Pixel, a call or text button opens Quo directly. The first test on the phone confirms the call side. If Quo's dialer doesn't open, the phone shows the **Call or text** page, which still places the call through the phone's own app.
- Pages differ by browser, so a test of these links has to give an Android User-Agent.
- Another Android texting app can be named by changing `QUO_ANDROID_PACKAGE`, but the text link uses Quo's own link format and would need changing too.
