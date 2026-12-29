# Sandboxing

Permissions decide whether a command runs. A sandbox decides what it can
reach once running, whatever the model meant or an injected instruction
told it. Running the tests runs code from the repository, and
installing a package runs its install scripts: approving a command means
trusting everything it starts.

## Two walls

A useful sandbox needs both:

- **Files.** Commands may write only in the project folder and a temporary
  one, and are kept away from secrets such as `~/.ssh`, cloud credentials
  and `.env` files.
- **Network.** No network at all, or only an allow-list of hosts, such as
  the package registry, usually enforced by a proxy.

Anthropic's post on Claude Code's sandbox argues for both: without
network limits, a fooled agent can send away your SSH keys; without file
limits, it can escape, for example by editing a file that later runs
outside the sandbox. Topic 11, Agents, named the dangerous mix, Simon
Willison's lethal trifecta: private data, untrusted content and a way to
send data out. An agent that reads the web and your code has the first
two; the network wall removes the third, but only for the commands it
covers. The agent's own web tool is a way out too, since data can ride
in a URL, so ask before each new domain. And an allowed host receives
whatever a command sends it.

## Stronger and weaker walls

- **The operating system's own sandbox, per command.** As of December
  2026, Codex CLI's sandbox and Claude Code's optional one both use
  Seatbelt on macOS and bubblewrap on Linux. It is cheap and works on your
  real files, but it shares your user account and your kernel. Claude
  Code's docs warn that it is no security boundary against whoever
  chooses the commands, such as a malicious repository, and that its file
  and web tools run outside it.
- **A container,** with Docker or Podman, sees only the folders you mount
  into it. Containers share the host's kernel, so a kernel flaw can let
  code out.
- **A stronger runtime.** gVisor puts a kernel of its own, running in user
  space, between the container and the host; a micro-VM such as
  Firecracker gives each sandbox its own kernel and boots in well under a
  second.
- **A remote machine,** ideally fresh for each task and thrown away
  afterwards: nothing on your laptop is in reach.

Pick by whose code the agent runs. Your own repository on your laptop
may need only the first; untrusted code from users needs one of the last
two.

Whatever the wall:

- **Keep credentials out.** Inject a narrow, short-lived token through the
  tool layer when a task needs one (topic 4, Structured output and tool
  use).
- **Protect `.git` and the agent's own settings.** A hook planted in
  `.git` can run outside the sandbox the next time anyone runs git. As of
  December 2026, Codex keeps `.git` and its own configuration folders
  read-only even where it may write.
- **Limit time, memory and processes,** so that a runaway loop or a fork
  bomb stops on its own.
- **Review the result.** A sandbox protects the machine, not the quality
  of the code that leaves it.

This wraps a command for `subprocess.run`: a throwaway container with no
network, a read-only system, limited resources, your user ID and only the
project mounted, `.git` read-only. The time limit runs inside the
container: a timeout on `subprocess.run` would kill only the `docker`
client, not the container.

```python
import os


def in_container(argv, project, image="python:3.12-slim", seconds=300):
    """Wrap a command to run in a fresh container with no network."""
    project = os.path.abspath(project)  # a bare name is a Docker volume
    mounts = ["--volume", f"{project}:/work"]
    if os.path.exists(os.path.join(project, ".git")):  # folder or file
        mounts += ["--volume", f"{project}/.git:/work/.git:ro"]
    return [
        "docker", "run", "--rm", "--init",
        "--network", "none",
        "--read-only", "--tmpfs", "/tmp",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--user", f"{os.getuid()}:{os.getgid()}",
        "--memory", "1g", "--cpus", "1", "--pids-limit", "256",
        *mounts, "--workdir", "/work",
        image, "timeout", "-s", "KILL", str(seconds), *argv,
    ]
```

Sources: [Claude Code sandboxing](https://code.claude.com/docs/en/sandboxing),
[Anthropic on sandboxing](https://www.anthropic.com/engineering/claude-code-sandboxing),
[Codex sandboxing](https://learn.chatgpt.com/docs/sandboxing),
[Codex approvals and security](https://learn.chatgpt.com/docs/agent-approvals-security),
[The lethal trifecta](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/),
[gVisor](https://gvisor.dev/docs/),
[Firecracker](https://firecracker-microvm.github.io/),
[docker run](https://docs.docker.com/reference/cli/docker/container/run/).
