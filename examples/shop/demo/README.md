# The shop as a public demo

Puts the example shop on the internet from a computer of your own, with rootless Podman and
[Tailscale Funnel](https://tailscale.com/docs/features/tailscale-funnel). You need no domain and
open no port.

- **One account for everyone.** The page to log in shows its name and password. It can't change
  the password, upload files, see accounts, or delete orders and products.
- **Fresh every hour.** The database is in memory, and a timer restarts the shop.
- **Shut in.** The shop has no network at all: the tunnel talks to it by way of a socket. It can't
  write to the disk, and has limits for memory, processor and processes. The tunnel reaches the
  internet, but no private addresses.

You need Podman 4.9 or newer, and systemd, as on Ubuntu 24.04 or Debian 13.

## 1. Set up Tailscale

In the [admin console](https://login.tailscale.com/admin):

1. Under *DNS*, turn on *MagicDNS* and *HTTPS Certificates*. The address will be
   `https://backroom-demo.<your tailnet>.ts.net`. *Rename tailnet* there gives you a nicer second
   part. Do that first, since it changes the addresses of your other machines too.
2. Under *Access controls*, add the tag and let it use Funnel:

   ```json
   "tagOwners": {"tag:demo": ["autogroup:admin"]},
   "nodeAttrs": [{"target": ["tag:demo"], "attr": ["funnel"]}],
   ```

3. **Keep the demo away from your other machines.** A new tailnet has a rule that lets everything
   reach everything, and that includes the demo. In that rule, change the `"*"` of `src`, and only
   that one:

   ```json
   "grants": [{"src": ["autogroup:member"], "dst": ["*"], "ip": ["*"]}],
   ```

   An older policy has `acls` in place of `grants`; change its `src` in the same way. Do other
   machines of yours have tags? Then add those tags to `src` too, or they can't start connections
   any more.
4. Under *Settings*, *Keys*, generate an auth key with the tag `tag:demo`. Leave *Reusable* and
   *Ephemeral* off.

## 2. Start it

As a user without special rights, on the computer that is to run it:

```sh
sudo loginctl enable-linger $USER
read -rs KEY && printf %s "$KEY" | podman secret create backroom-demo-key -; unset KEY
git clone https://github.com/vvangelovski/django-backroom.git
cd django-backroom
examples/shop/demo/deploy/install.sh
```

The first line lets the demo go on after you log out. The second waits for you to paste the key and press Enter, without showing it. Then see the
address:

```sh
podman exec backroom-demo-tunnel tailscale funnel status
```

A new address can take ten minutes until everybody can open it.

## 3. Check it

| Command | What you should see |
| --- | --- |
| `podman exec backroom-demo-tunnel timeout 10 tailscale nc <another machine> 22` | Nothing, or an error. If it answers with `SSH-`, the demo reaches that machine: look at step 1.3 again |
| `systemctl --user list-timers backroom-demo-reset.timer` | The next fresh start |
| `systemctl --user show backroom-demo -p MemoryCurrent -p MemoryMax -p CPUQuotaPerSecUSec` | How much it uses, and the limits |

## Who visits

`examples/shop/demo/deploy/stats.sh` shows the visitors, logins and pages of each day, and which
sites people came from. `stats.sh 7` shows only the last seven days.

Nothing is sent to anyone. The shop writes a line for each page to this computer's log, which the
hourly fresh start leaves alone. It has no addresses in it: a visitor is a code that changes every
day, so someone who comes back tomorrow counts again. Search engines and other programs that say
what they are don't count. The log is systemd's, which deletes old lines when it needs the space.

## Later

- **Update:** `git pull` and run `install.sh` again. The version of Backroom is in
  `deploy/Containerfile`.
- **See what's wrong:** `journalctl --user -u backroom-demo -u backroom-demo-tunnel`
- **Take it offline at once:** `systemctl --user stop backroom-demo-tunnel`
- **Remove it:**

  ```sh
  systemctl --user disable --now backroom-demo-reset.timer
  systemctl --user stop backroom-demo-tunnel backroom-demo
  rm -r ~/.config/backroom-demo ~/.config/containers/systemd/backroom-demo* ~/.config/systemd/user/backroom-demo-reset.*
  systemctl --user daemon-reload
  podman volume rm systemd-backroom-demo-socket systemd-backroom-demo-tunnel
  podman network rm systemd-backroom-demo
  podman secret rm backroom-demo-key backroom-demo-salt
  ```

  Then remove the machine in Tailscale's console.
- **A domain of your own:** Funnel only has addresses of Tailscale. With another tunnel, put its
  container in place of `backroom-demo-tunnel.container` and the domain in `DEMO_HOST`, in
  `backroom-demo.container`. It has to set `X-Forwarded-Proto` and `X-Forwarded-Host` itself,
  whatever a visitor sends.
