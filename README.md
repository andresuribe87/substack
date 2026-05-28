# substack-mcp

A local [MCP](https://modelcontextprotocol.io/) connector that lets Claude
read your Substack subscriptions, including the paid posts you've already
paid for.

> ⚠️ **Unofficial.** Substack has no public API. This connector calls the
> same private endpoints the substack.com web app uses (`/api/v1/...`).
> They can change at any time. Use this for your own personal reading, not
> for anything that needs to be reliable.

## What you get

The MCP server exposes these tools to Claude:

| Tool | What it does |
| --- | --- |
| `whoami` | Returns the currently authenticated Substack user. |
| `list_subscriptions` | Lists all publications you subscribe to (paid + free). |
| `list_recent_posts` | Recent posts across all your subscriptions (your "inbox"). |
| `list_publication_posts` | Browse one publication's archive. |
| `search_posts` | Keyword search, globally or within a publication. |
| `get_post` | Fetch the full text of a post. Paid content is included for posts you subscribe to. |

## Install

```bash
git clone https://github.com/andresuribe87/substack.git
cd substack
pip install -e .
```

Python 3.10+ is required.

## One-time login

Substack auth here is magic-link based, so first you authenticate from a
terminal:

```bash
substack-mcp login
```

You'll be asked for your email; Substack will send you a sign-in link.
In your email client, **right-click the sign-in button and "Copy link
address"** — don't click it — then paste the URL back into the CLI.

The CLI follows the link, captures the resulting `substack.sid` cookie,
and saves it to `~/.config/substack-mcp/session.json` (mode 0600).

To verify:

```bash
substack-mcp whoami
```

To remove the saved cookie:

```bash
substack-mcp logout
```

### Why "copy the link, don't click it"?

Magic links are single-use. If you click it in your browser, the cookie
lands in your browser, not in the CLI. By pasting the URL into the CLI,
the CLI is the one that "clicks" it and receives the session cookie.

## Wire it into Claude

### Claude Desktop

Edit `~/Library/Application Support/Claude/claude_desktop_config.json`
(macOS) or `%APPDATA%\Claude\claude_desktop_config.json` (Windows) and
add:

```json
{
  "mcpServers": {
    "substack": {
      "command": "substack-mcp",
      "args": ["serve"]
    }
  }
}
```

Restart Claude Desktop. The Substack tools will appear in the tool list.

### Claude Code

```bash
claude mcp add substack -- substack-mcp serve
```

## Use it

Once Claude can see the tools, ask things like:

- "What are the latest posts in my Substack subscriptions?"
- "Summarize the most recent post from astralcodexten."
- "Find anything in my subscriptions that talks about LLM evals."
- "Fetch https://example.substack.com/p/post-slug and summarize it."

## Troubleshooting

- **`AuthRequired` errors** — your cookie has expired. Run
  `substack-mcp login` again.
- **`email-login failed`** — Substack may have moved the endpoint; check
  the network tab on substack.com/sign-in and update
  `request_magic_link` in `client.py`.
- **Magic link did not yield a cookie** — make sure you copied the
  link from the email, didn't click it first, and pasted the full URL
  (including the `?token=...` query string).

## Layout

```
src/substack_mcp/
  cli.py       # `substack-mcp` command (login / logout / whoami / serve)
  server.py    # FastMCP server, tool definitions
  client.py    # HTTP client + Substack API wrappers
  session.py   # Cookie persistence
```

## License

MIT.
