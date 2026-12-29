# MCP: hosts, clients and servers

Without a shared protocol, every AI application needs its own connector
for every service it talks to: a chat app, an editor and a coding agent,
each wired separately to the same ticket system. The Model Context
Protocol (MCP) is an open protocol that replaces those pairings with one
interface: a service offers an MCP server, an application implements MCP
once, and any of the applications can use any of the servers. Its
designers cite the Language Server Protocol, which did the same for
editors and programming languages, as an inspiration.

## Three roles

- **Host:** the AI application the user works in, such as a chat app, an
  editor or an agent harness (topic 12, Agent harnesses). It calls the
  model, keeps the conversation, asks the user for consent and decides
  what each server may see.
- **Client:** a connector the host creates for one server. Each client
  speaks to exactly one server, so a host with five servers runs five
  clients.
- **Server:** a program that offers capabilities, namely tools, resources
  and prompts (page 3). It may be a local process or a remote service.

Among the specification's design principles is isolation: the host gives
each server only what a request needs, so no server sees the whole
conversation or what the other servers do. As of December
2026, the MCP site names Claude, ChatGPT, VS Code and Cursor among the
applications that act as hosts.

## JSON-RPC messages

MCP messages are JSON-RPC 2.0, in three kinds:

- A **request** has an `id`, a `method` and `params`, which every MCP
  request needs for its `_meta` (below). Plain JSON-RPC allows a null id;
  MCP requires a string or an integer.
- A **response** repeats the request's id and holds either a `result` or
  an `error` with a numeric `code` and a `message`. JSON-RPC's own codes
  are -32700 (parse error), -32600 (invalid request), -32601 (method not
  found), -32602 (invalid params) and -32603 (internal error). MCP
  reserves -32020 to -32099 for codes of its own, such as -32022 for a
  protocol version the server doesn't support.
- A **notification** has no `id` and gets no response: the receiver must
  not reply to it, even if it can't act on it.

## Versions, and the handshake that went away

Revisions of the specification are named by date. As of December 2026 the
current one is 2026-07-28, and it changed how a conversation between
client and server starts. Up to the 2025-11-25 revision, the client opened
with an `initialize` request carrying its protocol version, capabilities
and name; the server replied with its own, the client confirmed with a
`notifications/initialized` notification, and that agreement held for the
whole connection.

The 2026-07-28 revision removed the handshake and protocol-level sessions.
Every request now carries its protocol version and the client's
capabilities in `params._meta`, so any server instance can answer any
request. A server must answer `server/discover` with the versions and
capabilities it supports, and a server that can't speak the version a
request names returns error -32022 with the list it can. State that has
to last across calls, such as a shopping basket, becomes an explicit
handle that a tool returns and later calls pass back as an argument.

```python
request = {
    "jsonrpc": "2.0",
    "id": 7,
    "method": "tools/call",
    "params": {
        "name": "search_notes",
        "arguments": {"query": "passport renewal", "limit": 5},
        "_meta": {
            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientCapabilities": {},
            "io.modelcontextprotocol/clientInfo": {
                "name": "my-host", "version": "1.4.0",
            },
        },
    },
}
```

The specification lets a server serve both eras, and the official SDKs
adopt each revision on their own schedules. So check which revisions your
SDK and your host speak, and expect interviewers to know either design.

Sources: [MCP specification, 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28),
[MCP architecture](https://modelcontextprotocol.io/specification/2026-07-28/architecture),
[Base protocol](https://modelcontextprotocol.io/specification/2026-07-28/basic),
[Versioning](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning),
[Key changes in 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/changelog),
[MCP SDKs](https://modelcontextprotocol.io/docs/2026-07-28/sdk),
[JSON-RPC 2.0](https://www.jsonrpc.org/specification).
