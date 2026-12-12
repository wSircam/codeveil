# Security policy

codeveil exists to keep code private, so security reports are very welcome.

## Reporting a vulnerability

Please **do not open a public issue**. Report it privately through
[GitHub private vulnerability reporting](https://github.com/wSircam/codeveil/security/advisories/new).
Include the version (`codeveil-cli --version`), your OS and the steps to reproduce.

Useful reports include, for example:

- A real name, string or comment that reaches the model without being veiled or flagged by the
  leak report.
- A way to read or exfiltrate a saved API key or chat outside the trust boundary described in
  [API keys and security](https://wsircam.github.io/codeveil/api-keys/).
- A way to make codeveil send a key or code to a host the user did not configure.

## Supported versions

codeveil is in early development: only the latest release gets fixes.
