# Transports

A `tools/call` is the same JSON whether it crosses a pipe or the
internet. What changes with the transport is the plumbing around it: where
one message ends and the next begins, how a request is called off, and
how the conversation is torn down. The specification defines two
transports.

## stdio

The host starts the server as a subprocess and talks to it over its
standard streams. The client writes requests and notifications to the
server's stdin; the server writes responses and notifications to its
stdout; each message is one line of JSON with no newline inside it. A few
rules follow:

- **stdout carries MCP messages only.** One stray `print` corrupts the
  stream. Logs go to stderr, which the client may show, keep or ignore.
- **Only the host can reach the server,** since no port is open.
  Credentials come from the environment the host starts it with, not from
  MCP's OAuth flow, which is meant for HTTP.
- **Cancelling and stopping are messages and pipes.** To cancel a request
  the client sends a `notifications/cancelled` notification naming its
  id. To stop the server it closes the server's stdin, and a well-behaved
  server exits when its input ends.

stdio suits a server that works on the user's own machine: their files, a
local database, a command-line tool. A loop around this topic's exercise
is nearly a whole server:

```python
import json
import sys


def serve(handle, tools):
    """Answer newline-delimited JSON-RPC on stdin until it closes."""
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            response = {"jsonrpc": "2.0",
                        "error": {"code": -32700,
                                  "message": "Parse error"}}
        else:
            response = handle(message, tools)
        if response is not None:  # notifications get no reply
            # json.dumps escapes newlines, so one message is one line
            print(json.dumps(response), flush=True)
        print(f"handled {len(line)} chars", file=sys.stderr)
```

A parse error has no id, because none could be read. In a real server,
also catch failures inside `handle` itself and answer them with -32603,
so that one bad request can't end the loop.

## Streamable HTTP

The server runs as its own process behind one endpoint, such as the path
`/mcp` on its host, and serves many clients. Every client message is a
separate HTTP POST. The server answers a request with a single JSON object
or with a stream of server-sent events that can carry progress
notifications before the final response, and it answers an accepted
notification with `202 Accepted` and no body. Each request carries an
`MCP-Protocol-Version` header, which since 2026-07-28 must match the body,
and the new `Mcp-Method` header, so that gateways can route it without
parsing the JSON. That revision also dropped sessions, and change
notifications, such as a changed tool list, arrive on a long-lived
`subscriptions/listen` request instead of the GET stream that earlier
revisions used.

Two rules come up in security reviews:

- **Check where requests come from.** A server must validate the `Origin`
  header and answer `403` to a bad one, or a web page could use DNS
  rebinding to reach a server on the user's machine. A local HTTP server
  should listen on 127.0.0.1, not on every interface.
- **Authenticate.** For HTTP, MCP's optional authorization builds on OAuth
  2.1: the server acts as a resource server and must refuse any token
  that wasn't issued for it.

HTTP suits a server shared by a team or run by a vendor. The older
HTTP+SSE transport, from the first revision in 2024, is deprecated.

Sources: [Transports](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports),
[stdio](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio),
[Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http),
[Authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization),
[MCP security best practices](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices).
