# mydomain mcp

A small MCP server that lets Claude work with your own Linux computer. It runs on port 5002 and is reached through a Cloudflare Tunnel.

## Read this first (security)

- Treat your API key like your computer's password. Anyone who has it can control the files and services this server manages.
- Commands need your approval, but file writes and service restarts do not. Someone with the key could use those to run code **without approval**.
- Never upload `secrets.sh`. It is already listed in `.gitignore`.

## What you need

- Linux (Ubuntu or Mint) with Python 3.10 or newer
- A domain added to your Cloudflare account
- A Claude account that can add custom connectors

```bash
sudo apt update && sudo apt install -y git curl python3-venv psmisc
```

In this guide, replace `example.com` with your domain. Your address will be `https://mcp.example.com/mcp`.

## 1. Get the code and set your domain

```bash
cd ~
git clone https://github.com/galib-amir/mydomain-mcp.git mydomain-mcp
cd mydomain-mcp
sed -i 's/mcp\.example\.com/mcp.YOURDOMAIN.com/g' app.py
```

The server's file tools work in the `server/` and `site/` folders **next to** this folder (here `~/server` and `~/site`).

## 2. Create your API key

```bash
echo "export MCP_ADMIN_TOKEN=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')" > secrets.sh
chmod 600 secrets.sh
cat secrets.sh
```

The text after `=` is your key. You will paste it into Claude later.

## 3. Start the server

```bash
bash run_mcp.sh
```

The first run installs what it needs. When you see `Uvicorn running on http://127.0.0.1:5002`, leave this terminal open.

## 4. Set up Cloudflare Tunnel

Install `cloudflared` if you do not have it:

```bash
curl -L -o /tmp/cloudflared.deb https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb
sudo dpkg -i /tmp/cloudflared.deb
```

This guide uses a config file at `/etc/cloudflared/config.yml`. Follow **A** or **B**, not both.

### A. You already have a tunnel (for example on example.com)

Add `mcp.example.com` next to your existing address. Open the config:

```bash
sudo nano /etc/cloudflared/config.yml
```

Add these two lines **above** the `- service: http_status:404` line, keeping the same spacing as your other entries:

```yaml
  - hostname: mcp.example.com
    service: http://127.0.0.1:5002
```

Save (`Ctrl+O`, Enter, `Ctrl+X`). The name of your tunnel is on the `tunnel:` line. Then run:

```bash
cloudflared tunnel route dns YOUR_TUNNEL_NAME mcp.example.com
sudo systemctl restart cloudflared
```

If the first command asks for a certificate, run `cloudflared tunnel login` and try again.

### B. First time setting up a tunnel

```bash
cloudflared tunnel login
cloudflared tunnel create my-mcp
```

Log in and choose your domain in the browser. The second command prints a **tunnel ID**. Put it in place of `TUNNEL_ID` below:

```bash
sudo mkdir -p /etc/cloudflared
sudo cp ~/.cloudflared/TUNNEL_ID.json /etc/cloudflared/
sudo nano /etc/cloudflared/config.yml
```

Paste this, then change `TUNNEL_ID` and the domain:

```yaml
tunnel: my-mcp
credentials-file: /etc/cloudflared/TUNNEL_ID.json
ingress:
  - hostname: mcp.example.com
    service: http://127.0.0.1:5002
  - service: http_status:404
```

Save, then run:

```bash
cloudflared tunnel route dns my-mcp mcp.example.com
sudo cloudflared service install
sudo systemctl enable --now cloudflared
```

## 5. Check it in your browser

Open `https://mcp.example.com/mcp`.

You should see `{"error":"unauthorized"}`. **That means it works**, because the browser has no key.

| You see | Fix |
|---|---|
| Blank 404 page | `sudo systemctl restart cloudflared`, and check your config |
| 502 error | The server is not running. Run `bash run_mcp.sh` |
| 530 error or site not found | Run the `route dns` command again, then restart cloudflared |
| `Invalid Host header` (when connecting) | Check the domain in `app.py` (step 1), then restart the server |

## 6. Connect it to Claude

1. In Claude, open **Settings**, then **Connectors**, then **Add custom connector**.
2. Name it, and enter the URL `https://mcp.example.com/mcp` (keep the `/mcp`).
3. Choose the **API key** option, with **Authorization: Bearer**.
4. Paste your key (only the key, without the word `Bearer`).
5. Save, and turn the connector on in your chat.

If your screen only offers **Request headers**, use the name `Authorization` and the value `Bearer YOUR_KEY`.

## Approving commands

When Claude says a command is waiting, open a new terminal:

```bash
cd ~/mydomain-mcp && venv/bin/python approve.py
```

Read the command before typing `y`. Then tell Claude it is approved.

## Turning it off and on

Press `Ctrl+C` in the server terminal to stop. Run `bash run_mcp.sh` to start again. It does not start by itself after a reboot.
