# Security policy

AI Engineer Path runs on your machine and handles your API keys, so a security problem in it
matters. Thank you for taking the time to report one.

## Reporting a vulnerability

Please report it privately, through GitHub: on the repository's **Security** tab, choose
**Report a vulnerability**. Only the maintainer sees the report.

Please don't open a public issue, pull request or discussion about it, and don't put a real API
key in the report. If you found a key exposed somewhere, say where it is without copying it.

A useful report says:

- the version (`uv run practice --version`) or the commit you tested;
- your operating system, Python version and AI provider, if the problem involves one;
- the steps that show the problem, ideally from a fresh clone;
- what an attacker could do with it, and what they would need first.

## What happens next

The project is maintained in spare time, so replies are best effort. You'll hear back once the
report has been read, and again when there is a fix or a decision. A fix ships as a new release
with a GitHub security advisory, which credits you unless you'd rather it didn't.

## Supported versions

Only the latest release and the `main` branch get security fixes.

## What counts

These are in scope:

- a key that leaves your machine for anywhere but its own provider;
- a key that shows up unredacted in the app's output, error messages, logs, shell history or
  `progress.db`;
- a request sent before you agreed to it, or holding more than
  [Privacy & keys](docs/user-guide.md#privacy--keys) says it does;
- text the app displays, such as a model's reply, a web page's title or a test's output, that can
  send your terminal a control sequence;
- a file written outside the folders the app says it uses.

These are known limits, described in [Privacy & keys](docs/user-guide.md#privacy--keys), and not
vulnerabilities in themselves:

- Your solution code runs as you, not in a sandbox. Code written to find a key can still read
  `.env` or ask the keychain, and it can use the network.
- Redaction knows the shapes of provider keys and a few labelled patterns. A secret in any other
  shape, pasted into a question or your code, is sent as written.
- What a provider does with a request is up to its own terms.

A vulnerability in a dependency belongs with that project. Tell us too if the app uses the
dependency in a way that exposes you.

## If your own key leaked

Revoke it in your provider's console first, then create a new one and store it with
`uv run practice setup`. Deleting the key from a file or from git history doesn't make it safe
again.
