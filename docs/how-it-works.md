# How it works

## The round trip

1. **You write** a message and add code: paste it, attach files or folders, or paste a GitHub pull
   request link.
2. **codeveil veils it locally.** Each code block is tokenized with a lexer for its language
   (chosen from the file extension, never guessed). Project names become neutral aliases such as
   `Cls1` or `fn1`, string contents and comments are replaced, and URLs, emails, hosts and IPs in
   the message become markers like `URL_1`. The aliases are saved in the chat's alias map.
3. **You review** the exact text that will be sent in the **Review** tab, with the leak report.
4. **The model answers** using the aliases. When it proposes a new name it uses a `NEW_` prefix
   (for example `NEW_locale`), so codeveil can tell new names from veiled ones.
5. **codeveil restores** the answer back to your real names. You can give a real name to any
   `NEW_` name, and the alias map remembers it for the rest of the chat.

The alias map and your real code never leave your machine.

![A chat with restored answers](assets/screenshots/chat-dark.png)

## What stays readable: allowlists

Veiling every name would leave the model with nothing to work with. Names from public APIs stay as
they are, so the model still knows what `RecyclerView`, `List` or `viewModelScope` mean:

- **Base lists** per language (Android, Java, Kotlin stdlib, Apple SDKs and so on), bundled in
  `codeveil/data/base/`.
- **Library packs** (`codeveil/data/libs/`), one per third-party library such as Retrofit or Room.
  A pack turns on only when one of your sends imports something from that library.
- **Team lists** for neutral conventions shared by a team.
- **Personal lists** (`user.txt`, `terms.txt`) in your `CODEVEIL_HOME`, never in the repository.

Everything else is veiled. Adding a word to a shared list makes it readable for every user, so the
review rules are strict: see [Contributing](developers/contributing.md).

## The leak report

Before sending, codeveil scans the final text for anything that could still reveal your code: real
names that survived, emails, URLs, hosts, IPs and terms from your personal lists. Each finding is
highlighted in the final text. While there are findings, sending needs an explicit
"I understand the risk".

![The Review tab with two findings](assets/screenshots/review-light.png)

After the answer comes back, the **Review of the last send** summarizes what was veiled and warns
about anything that could not be restored.

## Pull request reviews

Paste a link to a GitHub pull request or compare page and codeveil asks the GitHub CLI (`gh`,
installed and signed in by you) for the changed files. Each file becomes at most two snippets, the
base and head versions with only the changed lines and some context, and those go through the
normal veiling. The link, owner, repository, branch names, title and description are never sent,
and files in a language codeveil cannot veil are skipped and listed back to you.

## What it does not do

codeveil reduces what a model can learn from your code; it is not a guarantee. Logic, structure
and public API usage stay visible on purpose, so the model can help. Always read the Review tab
before sending, and see [API keys and security](api-keys.md) for the trust boundary of the app
itself.
