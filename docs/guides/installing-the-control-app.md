---
title: Installing the control app on a phone or computer
summary: How to get a control app account, connect to Tailscale, sign in, install the app on the Pixel or a Fedora workstation and turn on its notifications, and what to do when it will not open, sign in or notify.
audience: [owner, staff]
visibility: internal
status: current
updated: 2026-12-22
tags: [guides, control-app, install, tailscale, sign-in, notifications]
related: [docs/decisions/0166-the-staff-account-link.md, docs/decisions/0149-call-and-text-buttons-open-quo.md, docs/decisions/0148-notification-settings-and-one-way-to-notify.md, docs/decisions/0141-the-day-of-a-job.md, docs/guides/running-a-job-day.md, docs/decisions/0140-push-notifications-in-the-control-app.md, docs/reference/control-app.md, docs/guides/finding-a-customer.md, docs/architecture/network-and-access.md, docs/decisions/0046-control-app-django-htmx.md, docs/decisions/0052-django-sign-in-over-tailscale.md, docs/decisions/0068-control-app-https-static-and-sign-in.md]
---

# Installing the control app on a phone or computer

The control app is a private web page on the production host that can be installed like an app. It opens only on devices connected to the business's Tailscale network, and everyone signs in with their own account. Its address is `https://` followed by the server's tailnet name. To find the name, look at the first name in `DJANGO_ALLOWED_HOSTS` in the server's `.env`, or run `sudo tailscale serve status` on the server, which prints the full `https://` address. Tailscale must be on for the address to open. [control-app.md](../reference/control-app.md) gives its form.

## Step 1: Get an account

The owner creates each account on the server. The first account, the owner's, is a superuser, which can also open the Django admin:

```bash
cd /srv/dixie-detail
sudo docker compose exec app python manage.py createsuperuser
```

It asks which staff member the account is for (a number from the list, or 0 for none), then a username, an email address (can be left blank) and a password of at least 12 characters. For anyone else, create an ordinary account in the Django admin under **Users**, without the superuser box ticked. **Staff member** asks whose account it is, or none. Job notifications reach a person only through the account on their staff record, so check it on **More → Staff** ([decision 0166](../decisions/0166-the-staff-account-link.md)). To reset a password: `sudo docker compose exec app python manage.py changepassword USERNAME`.

When someone leaves, untick **Active** on their account instead of deleting it. An account linked to a staff record can't be deleted.

## Step 2: Connect the device to Tailscale

1. Install the Tailscale app and sign in to the business's tailnet. The owner approves new devices in the Tailscale admin console.
2. On a phone, open the Tailscale app's settings and turn on **Use Tailscale DNS**, so the phone can find the server by its tailnet name.
3. Leave Tailscale connected whenever you use the control app.

## Step 3: Sign in

Open the control app's address in Chrome and sign in with your username and password. You stay signed in on that device for two weeks, or until you tap **More**, then **Sign out**.

## Step 4: Install it

**On the Pixel:**

1. In Chrome, with the control app open, tap the three-dot menu.
2. Tap **Add to home screen**, then **Install**.
3. The Dixie Detail icon, white "DD" on red, appears on the home screen. It opens in its own window, without Chrome's address bar.

**On a Fedora workstation:** in Chrome or Chromium, click the install icon at the right end of the address bar, or open the three-dot menu and choose **Cast, save and share**, then **Install page as app**. It then appears in the app list like any other program. Firefox cannot install web apps; bookmark the address instead.

## Step 5: Turn on notifications

The control app can notify you of new appointments and changes to your jobs, new action items, a morning digest, your day's jobs and, if you want, customers' texts ([decisions 0140](../decisions/0140-push-notifications-in-the-control-app.md) and [0148](../decisions/0148-notification-settings-and-one-way-to-notify.md)). Each person turns them on on each of their own devices.

1. Open the installed app (on the Pixel, from the home screen icon, not a Chrome tab), then tap **More**, then **Notifications**.
2. Tap **Turn on notifications on this device**, and **Allow** when the phone or browser asks.
3. The screen says "On: this device gets your notifications.", and the device appears under **Your devices**. Tap **Send a test notification**; it arrives within a few seconds.
4. Under **What to notify you of**, tick what you want and untick what you don't, then tap **Save**. It applies to all your devices.

| Setting | What it notifies you of | To start |
| --- | --- | --- |
| **New appointments** | Each job booked and assigned to you, on the website, in the app or from a request, and being added to a job's crew | On |
| **Appointment changes** | A change to a job assigned to you: its date and time, its services, or a cancellation, old value then new, such as "Tue Dec 8, 8:00 AM → Wed Dec 9, 8:30 AM" or "Booked → Canceled" | On |
| **New action items** | Each new action item on **Alerts**: a job to call and confirm, a request, a STOP or HELP reply, a customer match, a payment to follow up, or a system problem such as a stuck text | On |
| **Morning digest at** | Today's jobs, the unconfirmed jobs in the next 48 hours and how many alerts are open, at the time you pick, from 1:00 to 10:00 in the morning; "No jobs today" on a day without any | On, 7:00 |
| **Today's job alerts** | Time to leave, Arrived and Completed for your jobs ([running-a-job-day.md](running-a-job-day.md)), and a Tap to Pay payment you're waiting for | On |
| **SMS text notifications** | Each ordinary text from a customer, separate from the phone's own text notifications. Off, customers' texts aren't on your **Alerts** either; they are still saved on the customer's record | Off |

You're never notified of a job you booked or changed yourself. A job with nobody assigned notifies the default staff member. When nobody on the job has an account, the managers are notified, with the assigned person's name. Test bookings notify like real ones, with "(test)" after the title.

5. At the bottom of the screen, **Your last notifications** lists the last 20 sent to you, and **Not sent** the last 20 that didn't go, with why, such as "You booked it yourself", "Appointment changes is off" or "No device turned on".

Notifications show a customer's first name, the service and the date (and the times, for a change or a job alert), never a phone number, an address or a text's words, since they appear on the lock screen. Several within a minute come as one, such as "1 new appointment, 3 action items", which opens the app's first screen (**Alerts**, when every one is an action item); a single one opens its own screen. Tapping one opens the app, so Tailscale must be on to see the screen, though the notification itself arrives without it.

To stop them on a device, tap **Turn off on this device** there, or **Remove** next to it under **Your devices** from any of your devices.

**Before the first device (the owner, once):** the server needs its key pair.

1. On the workstation, in a desktop session, run `tools/vapid-keys.sh` from the repository. It needs `wl-copy` (`sudo dnf install wl-clipboard`).
2. It puts the private key on the clipboard. In Bitwarden Secrets Manager, project "Dixie Detail", create the secret `VAPID_PRIVATE_KEY` and paste it as the value. Then press Enter in the terminal, which clears the clipboard. The private key is never printed or saved to a file.
3. It prints `VAPID_PUBLIC_KEY=…`. Add that line to the production host's `.env` (it isn't secret), and to the `DOT_ENV` copy in Bitwarden.
4. Deploy (`ops/deploy.sh`). **More, Notifications** then says "Sending: Ready". Until then it names what is missing, such as "No VAPID_PRIVATE_KEY in the calendar worker."

Make a new pair only if the private key may have leaked: every device then stops getting notifications until it is turned on again.

## Using it with one hand

The bar along the bottom of the phone screen has the tabs: **Today**, **Schedule**, **Book**, **Customers** and **More**, which holds every setting. The bell at the top opens **Alerts** from any screen; a small red count on it means an action item is open. The magnifying glass beside it finds a customer. On a computer the tabs are down the left side. The app opens on **Today**; to open on the schedule, tap **Schedule** beside **Opens on**, at the bottom of **More**. Each phone or computer keeps its own. Each screen's main button, such as **Save** or **Add a customer**, sits just above that bar, within reach of your thumb. A screen below a tab has a back arrow beside its title.

**Calls and texts go through Quo.** On the Pixel, every **Call** and **Text** button opens the Quo app directly: a call with the number in Quo's dialer, a text in the customer's conversation from the business number ([decision 0149](../decisions/0149-call-and-text-buttons-open-quo.md)). There is no "Open with" question, and nothing to change in the phone's settings. Install Quo and sign in to it first. Without Quo, the buttons open a **Call or text** page that hands the number to the phone's own app. On a computer they open whatever the computer uses for calls and texts.

## When it will not open or sign in

- **"Can't reach the control app"** in the installed app, or Chrome saying the site cannot be reached: Tailscale is off or not connected, or there is no signal. Connect Tailscale and tap **Try again**. If the server itself is down, see [../operations/monitoring.md](../operations/monitoring.md).
- **"Bad Request (400)":** the address typed is not one the app accepts. Use the tailnet address exactly; see [../operations/troubleshooting.md](../operations/troubleshooting.md).
- **"Forbidden (403)" after tapping Sign in:** the page was opened by an address other than the tailnet address, or it was left open so long that its form expired. Open the tailnet address again and sign in from a freshly loaded page.
- **"Your username or password is not right":** check the username and password, or ask the owner to reset the password as in Step 1.
- **No "Install" option in Chrome:** the page was not opened over `https://` at the tailnet address. Only that address can be installed.
- **"Notifications are blocked for this app":** the permission was refused once. On the Pixel, long-press the app icon, tap **App info**, then **Notifications**, and allow them; in Chrome on a computer, click the icon left of the address and allow **Notifications**. Then open **More, Notifications** again.
- **"Notifications aren't set up on the server yet (VAPID_PUBLIC_KEY)":** the owner hasn't made the key pair yet (Step 5).
- **A notification you expected never came:** look under **Not sent** at the bottom of **More, Notifications**; it says why, such as a setting that is off or no device turned on. One under **Your last notifications** marked "not delivered" names the device's refusal.
- **The test notification never arrives:** check **Sending** at the top of **More, Notifications**. "Not sending" names what is wrong. "It may be stopped" means the calendar worker isn't running ([../operations/troubleshooting.md](../operations/troubleshooting.md)). A device showing "last refused" was turned down by its push service: tap **Turn off on this device**, then turn it on again. On the Pixel, also check that battery saver isn't holding back Chrome.
